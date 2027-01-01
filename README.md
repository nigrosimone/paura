# paura

A fast HTTP/1.1 server framework written in [Blood](https://github.com/anomalyco/blood). It has routes, middleware, JSON, compression, files and TLS, and one epoll loop for each CPU.

> [!WARNING]
> **paura is experimental.** I made it to see how fast a server in this language can be. Do not use it in production.
>
> **Blood itself is early pre-alpha**, and it changes a lot without backward compatibility. A new version of Blood can break paura, and the API of paura can change too.

**First of 173 frameworks** in the HTTP/1.1 ranking of [HttpArena](https://http-arena.com), with 4.4 million requests per second on 32 cores. The entry still waits for the review: see [Benchmark](#benchmark).

## Quickstart

It runs on Linux x86-64 only. It needs Blood 0.0.28, and OpenSSL 3 with its headers.

`package.blood`, with the commit you want to use:

```blood
Package {
    name: "hello"
    version: "0.1.0"
    entry: "hello.main"
    deps: [Dep {
        name: "paura"
        source: .Git { url: "https://github.com/nigrosimone/paura.git", rev: "COMMIT" }
        caps: [.Clock, .Net, .Process, .Scheduler, .Stdio]
        allow_ffi: true
    }]
}
```

`main.blood`:

```blood
namespace hello

/// Each worker has its own state.
priv struct State { visits: i64 }

priv fn index(mut c: paura.Ctx, mut s: State) {
    s.visits += 1
    c.write("Hello! Visits: ")
    c.write_int(s.visits)
}

priv fn build() -> (paura.App<State>, State) {
    let app: paura.App<State> = paura.App.new<State>()
    app.get("/", index)
    (move app, State { visits: 0 })
}

pub fn main() {
    provide { std.sys.Host, paura.Kernel, std.tasks.PoolTasks } {
        paura.run(paura.Settings { port: 8080 }) { build() }
    }
}
```

Then:

```sh
blood pkg lock
blood pkg fetch
blood build hello.main --release -o hello
./hello    # http://127.0.0.1:8080
```

## Guide

The lines that begin with `app` go in `build`.

### Routes

A parameter takes one segment of the path. Handlers read them by position.

```blood
priv fn user(mut c: paura.Ctx, mut _s: State) {
    let .Some(id) = c.param_int(0) else { c.respond(404, [], .Text("no such user")); return }
    c.write("user ")
    c.write_int(id)
}

app.get("/users/{id}", user)
app.route(paura.Method.Put, "/users/{id}", user)
```

### Request

| What | How |
|---|---|
| Parameter of the path | `c.param_int(0)`, `c.param_text(0)` |
| Parameter of the query | `c.query_int("page")`, `c.query_text("q")` |
| Header, with the name in lower case | `c.header("x-key")` |
| Body | `c.body()`, `c.body_int()` |
| Field of a form | `c.form_text("name")` |
| JSON | `c.read_json(mut doc)` |

`param_text`, `query_text` and `form_text` are decoded, `body` and `header` give the bytes as they came.

### Answer

In one call, with status, headers and body:

```blood
priv fn create(mut c: paura.Ctx, mut _s: State) {
    c.respond(201, [("Location", "/users/7")], .Text("made"))
}

/// A long file is sent in parts, so the memory does not grow with its size.
priv fn page(mut c: paura.Ctx, mut _s: State) {
    c.respond(200, [], .File("public", c.param_text(0) ?? ""))
}

app.post("/users", create)
app.get("/pages/{name}", page)
```

Or in pieces, with `c.status`, `c.set_header` and `c.write`.

With `c.wait` the answer comes some milliseconds later, and the worker serves the others in the meantime. There is an example in [tests/app](tests/app/app.blood).

### JSON

Structs are written directly into the answer. What comes from the client is read as a document of any shape.

```blood
@derive(paura.ToJson) struct Greeting { message: str, length: u64 }

priv fn greet(mut c: paura.Ctx, mut _s: State) {
    let doc = paura.Doc.new()
    if !c.read_json(mut doc) { c.respond(400, [], .Text("not JSON")); return }
    let .Some(name) = doc.get(doc.root(), "name") else { c.respond(400, [], .Text("no name")); return }
    c.json(Greeting { message: "Hello!", length: doc.text_of(name).len })
}

app.post("/greet", greet)
```

### Middleware

It runs for all the routes, in order. `use_before` can stop a request with its own answer, `use_after` can change what the handler wrote.

```blood
priv fn key(mut c: paura.Ctx, mut _s: State) -> bool {
    if c.header("x-key") is .Some(_) { return true }
    c.respond(401, [], .Text("no key"))
    false
}

app.use_before(key)
app.use_after(paura.compress)    // brotli or gzip, for the clients that take it
```

### TLS and the other settings

TLS 1.2 and 1.3 are made by OpenSSL, on a second port. Set `tls_port`, `cert` and `key` in `paura.Settings`. If the `tls` module of the kernel is loaded, the kernel encrypts.

The number of workers, the limit on the body, the time for idle connections and the rest are in [src/run.blood](src/run.blood), each one with its default.

## What is missing

- HTTP/2 and WebSocket.
- Reading a body in parts: a request is read all before the handler.
- Ranges and `ETag` for files.

## How it works

- **One thread for each CPU**, with its own epoll loop and its own `SO_REUSEPORT` listeners. The workers share almost nothing.
- **Sockets in the order of the client's CPU** (`SO_INCOMING_CPU`). A client with many connections gets its answers one after the other, so it wakes up one time and not one for each answer.
- **Answers in batches.** The handlers run first, then the answers go out. A batch of 3 or more uses one `io_uring` call, if the kernel allows it.
- **Few workers when there is little to do.** A CPU that wakes up for one request is expensive, so the workers move their connections to a few of them. A worker that is full gives a part back, and one with 32768 connections takes no more.
- **Little memory for a quiet connection:** a row of 20 bytes, and about 4 KB in the kernel.

The order, the batches and the moves can be turned off in the settings.

## Benchmark

paura is **first of 173 frameworks** in the HTTP/1.1 ranking of [HttpArena](https://http-arena.com), with 6908 points of 7000:

| | Framework | Points |
|---|---|---|
| **1** | **paura** | **6908** |
| 2 | necronomicon | 6502 |
| 3 | valk | 6461 |
| 4 | plod | 6390 |
| 5 | aegon | 6374 |

It is first in 7 profiles of 10 (json is new and does not count in the points yet):

| Profile | Connections | Result | Position |
|---|---|---|---|
| baseline | 4,096 | 4,416,878 requests/s | **1** of 173 |
| limited-conn | 4,096 | 2,781,675 requests/s | **1** of 173 |
| json | 4,096 | 565,506 requests/s | **1** of 43 |
| json-comp | 4,096 | 1,127,213 requests/s | **1** of 163 |
| latency-10k | 1,024 | 15.4 us of CPU for a request, p99 96 us | **1** of 172 |
| latency-1m | 1,024 | 15.6 us of CPU for a request, p99 179 us | **1** of 172 |
| 8gbit | 512 | 31.7 us of CPU for a request, p99 164 us | **1** of 162 |
| async | 32,000 | 2,950,626 requests/s | 2 of 165 |
| connections-1m | 1,000,000 | 18.2 us of CPU for a request, p99 442 us | 3 of 74 |
| json-tls | 4,096 | 1,833,457 requests/s | 9 of 164 |

The numbers are from [the run of the arena](https://github.com/http-arena/HttpArena/pull/2249#issuecomment-8267396718) on 2026-12-31, with commit `7db58fd`, in tuned mode, on 32 cores of a Threadripper PRO 3995WX. The entry waits for the review, so it is not on the board yet. I calculated the positions with the formula and the data of the arena on 2027-01-01, with all its frameworks, also the experimental ones. Engines have another ranking.

The same kinds of load, in small, on your machine:

```sh
tests/build.sh
tests/bench.sh 2    # the number of workers, the other CPUs are for the client
```

It is good to compare two versions. The numbers are not comparable with the arena: the machine is another one and this build has no PGO.

## Tests

```sh
tests/build.sh      # also needs gcc, python3 and openssl
tests/run.sh        # needs libbrotlidec
tests/workers.sh
tests/gather.sh
```

## Prior art

- [uWebSockets](https://github.com/uNetworking/uWebSockets) inspired the design: one loop for each thread with nothing in common between them, and answers that are collected and sent together.
- [viltrum](https://github.com/Tuntii/viltrum) had the idea to send a batch with one `io_uring` call.

## License

[Apache-2.0](LICENSE)
