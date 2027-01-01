# paura

An HTTP/1.1 server framework written in [Blood](https://github.com/anomalyco/blood), with ideas from
[uWebSockets](https://github.com/uNetworking/uWebSockets).

It is an experiment, to see how fast a server in this language can be. Blood is a pre-release and
the API can change, so do not use it in production. It runs on Linux x86-64 only.

## Quickstart

```blood
namespace hello

@derive(paura.ToJson) struct Hello { message: str, visits: i64 }

/// Each worker has its own state.
priv struct State { visits: i64 }

priv fn index(mut c: paura.Ctx, mut _s: State) { c.write("Hello!") }

priv fn visits(mut c: paura.Ctx, mut s: State) {
    s.visits += 1
    c.json(Hello { message: "Hello!", visits: s.visits })
}

priv fn user(mut c: paura.Ctx, mut _s: State) {
    let .Some(id) = c.param_int(0) else { c.respond(404, [], .Text("no such user")); return }
    c.write("user ")
    c.write_int(id)
}

/// `/search?q=two%20words`
priv fn search(mut c: paura.Ctx, mut _s: State) {
    let q = c.query_text("q") ?? ""
    c.respond(200, [("Cache-Control", "no-store")], .Html("<p>${q.len} bytes</p>"))
}

priv fn page(mut c: paura.Ctx, mut _s: State) { c.respond(200, [], .File("public", c.param_text(0) ?? "")) }

/// Runs before the handlers. The answer is this one when it returns false.
priv fn key(mut c: paura.Ctx, mut _s: State) -> bool {
    if c.header("x-key") is .Some(_) { return true }
    c.respond(401, [], .Text("no key"))
    false
}

priv fn build() -> (paura.App<State>, State) {
    let app: paura.App<State> = paura.App.new<State>()
    app.get("/", index)
    app.get("/visits", visits)
    app.get("/users/{id}", user)
    app.get("/search", search)
    app.get("/pages/{name}", page)
    app.use_before(key)
    app.use_after(paura.compress)
    (move app, State { visits: 0 })
}

pub fn main() {
    provide { std.sys.Host, paura.Kernel, std.tasks.PoolTasks } {
        paura.run(paura.Settings { port: 8080 }) { build() }
    }
}
```

In `package.blood`, with the commit you want to use:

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

It needs Blood 0.0.28, and OpenSSL 3 with its headers.

## What it does

- Routes with parameters, and a state for each worker.
- Middleware for all the routes, in order: `app.use_before` can stop a request with its own answer, `app.use_after` can change what the handler wrote.
- The request: headers, parameters of the path and of the query, the body as bytes, JSON or a form.
- The answer in one call, with status, headers and body: `c.respond(201, [("Location", "/users/7")], .Text("made"))`, or `c.respond_json`. Or in pieces, with `c.status`, `c.set_header` and `c.write`.
- Files as a body: `.File(directory, name)`. A long one is sent in parts, and the memory does not grow with its size. There are no ranges and no `ETag`.
- JSON: `c.json(x)` writes a struct that derives `paura.ToJson`, `c.read_json` and `c.write_json` work on a document of any shape.
- gzip and brotli, with `app.use_after(paura.compress)`.
- TLS 1.2 and 1.3 with OpenSSL. Set `tls_port`, `cert` and `key`. The kernel encrypts when its `tls` module is loaded.
- Delayed answers, with `c.wait`, that do not block the worker.
- Requests in a pipeline, chunked bodies, `Expect: 100-continue`, limits on the body and on idle connections.

There is no HTTP/2 and no WebSocket. A request is read all before the handler, and only a file is sent in parts.

## How it works

- One thread for each CPU, with its own epoll loop and its own `SO_REUSEPORT` listeners.
- The ready sockets are served in the order of the CPU their client sends from (`SO_INCOMING_CPU`), so a client with many connections wakes up one time and not one for each answer.
- The handlers of a batch run first, then the answers go out. A batch of 3 or more uses one `io_uring` call, if the kernel allows it.
- With little load, the workers move their connections to a few of them, because a CPU that wakes up for one request is expensive. A worker that is full gives a part back, and one with 32768 connections takes no more.

Every one of these can be turned off in [Settings](src/run.blood).

## Benchmark

From [HttpArena](https://http-arena.com), on 2026-12-31, with commit `7db58fd`. The server had 32 cores with 2 threads each. It is the run of [this pull request](https://github.com/http-arena/HttpArena/pull/2249#issuecomment-8267396718), which waits for the review, so these numbers are not on the board yet.

| Profile | Connections | Requests/s |
|---|---|---|
| baseline | 4,096 | 4,416,878 |
| limited-conn | 4,096 | 2,781,675 |
| async | 32,000 | 2,950,626 |
| json | 4,096 | 565,506 |
| json-comp | 4,096 | 1,127,213 |
| json-tls | 4,096 | 1,833,457 |

In the others the rate is fixed, and what counts is the cost of a request and its latency.

| Profile | Connections | Requests/s | CPU for a request | Mean | p99 |
|---|---|---|---|---|---|
| latency-10k | 1,024 | 9,981 | 15.4 us | 61 us | 96 us |
| latency-1m | 1,024 | 997,874 | 15.6 us | 93 us | 179 us |
| connections-1m | 1,000,000 | 249,955 | 18.2 us | 98 us | 442 us |
| 8gbit | 512 | 49,442 | 31.7 us | 88 us | 164 us |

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

## License

[Apache-2.0](LICENSE)
