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
    let .Some(id) = c.param_int(0) else { c.status(404); return }
    c.write("user ")
    c.write_int(id)
}

priv fn build() -> (paura.App<State>, State) {
    let app: paura.App<State> = paura.App.new<State>()
    app.get("/", index)
    app.get("/visits", visits)
    app.get("/users/{id}", user)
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

- Routes with parameters, functions before and after the handlers, and a state for each worker.
- JSON: `c.json(x)` writes a struct that derives `paura.ToJson`, `c.read_json` and `c.write_json` work on a document of any shape.
- gzip and brotli, with `app.use_after(paura.compress)`.
- TLS 1.2 and 1.3 with OpenSSL. Set `tls_port`, `cert` and `key`. The kernel encrypts when its `tls` module is loaded.
- Delayed answers, with `c.wait`, that do not block the worker.
- Requests in a pipeline, chunked bodies, `Expect: 100-continue`, limits on the body and on idle connections.

There is no HTTP/2, no WebSocket, no static files and no streaming: a request is read all before the handler, and the answer is sent all after it.

## How it works

- One thread for each CPU, with its own epoll loop and its own `SO_REUSEPORT` listeners.
- The ready sockets are served in the order of the CPU their client sends from (`SO_INCOMING_CPU`), so a client with many connections wakes up one time and not one for each answer.
- The handlers of a batch run first, then the answers go out. A batch of 3 or more uses one `io_uring` call, if the kernel allows it.
- With little load, the workers move their connections to a few of them, because a CPU that wakes up for one request is expensive. A worker that is full gives a part back.

Every one of these can be turned off in [Settings](src/run.blood).

## Tests

```sh
tests/build.sh      # also needs gcc, python3 and openssl
tests/run.sh        # needs libbrotlidec
tests/workers.sh
tests/gather.sh
```

## License

[Apache-2.0](LICENSE)
