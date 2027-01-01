# Requests

## Headers, cookies and logins

```sh
vein -u https://example.com -H "Cookie: session=abc" -H "X-Bug-Bounty: my-handle" -vc
```

Headers go to the target with every request. When they carry a `Cookie` or `Authorization`, vein leaves out paths that would log you out, such as `/logout`.

Being logged in also means that links are opened as you. Keep vein away from anything that changes data:

```sh
vein -u https://example.com -H "Cookie: session=abc" -vc -ep /admin/delete,logout,unsubscribe
```

`-ep` takes paths, which cover everything below them, and regexes. It holds for every request to the target, fingerprinting included, however the path is written: `/admin/%64elete` and `/admin;x/delete` are covered too.

`-ua` sets the user agent. Without it, vein picks that of a current browser for each run, and [keeps the versions up to date](wordlists.md#downloads). With `-duc` it uses the versions it learned last, or the built-in ones. `-v` tells when all of them are over two months old, which some firewalls distrust: run `vein -uw` or set `-ua`.

## Certificates

Certificates of targets are not verified unless you add `-vc`, because test systems often have self-signed ones. Use it when you send cookies or tokens: vein then refuses a target with a bad certificate and doesn't fall back to `http` because of it. Without it, vein warns once when a session goes to an unchecked host.

Write `https://` in front of the target to rule out plain `http` when nothing answers on `https`. The certificate of an https `-proxy` is never checked.

## Redirects

When the front page redirects, vein scans where it leads, as long as that is the same host or its `www.` twin, `http` to `https` included. `-fr` allows any other host, which then gets your `-H` headers too, so check that you may test it.

## Methods and bodies

```sh
vein -u https://example.com -x GET,POST                  # every path with both methods
vein -u https://example.com/api -body '{"id":1}'         # POST, as JSON
vein -u https://example.com/api -x PUT -body @body.json  # body from a file
```

> [!CAUTION]
> vein sends the methods you name to every path it tries. PUT, PATCH and DELETE, and often POST, can change data on the target.

- Without `-x`, `-body` or `-rr`, vein never sends POST, PUT, PATCH or DELETE. Endpoints that the target mentions with one of them are [listed as not checked](results.md#endpoints-that-were-not-checked). To check those that take POST, add `-x GET,POST`.
- Fingerprinting always uses plain GET, with your headers.
- The body goes with every method except GET and HEAD, or with GET when that is the only one. Its content type comes from `-H`, the saved request, or a look at the body. Binary bodies don't work.
- With methods that take a body, 400, 411, 415 and 422 count as hits too, because an endpoint that complains about its input exists.
- With several methods, an answer that is the same as for another method is left out, and so is "method not allowed" when another one works.
- Results show the method when it isn't GET.

## A request saved from Burp

```sh
vein -rr login.txt                                       # method, headers, cookies, body and host of the request
vein -rr login.txt -u https://staging.example.com/api/   # same, somewhere else
```

`-rr` reads a raw request, which Burp writes with "Copy to file". Flags win over what the file says. The scan starts at the root of the host, so add `-u` to aim at a folder. vein tries `https` first, then `http`.

## Proxies

`-p http://127.0.0.1:8080` sends everything for the target through a proxy, `http` or `socks5`. Downloads and AI requests don't use it.

`-vc` checks the target's certificate through a proxy as well. For `https` targets, an `http` proxy only learns the host name and port, never your `-H` headers.
