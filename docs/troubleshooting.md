# Troubleshooting

### It finds nothing

- Look at the fingerprint with `-fpo -v`. If the technology is missing, name it: `-t laravel`.
- If the front page says little, point vein at a page that says more: `-tu /app/login`.
- The target may answer everything the same way. `-nac` shows what was left out, with a lot of noise.
- The application may live in a folder: `-u https://example.com/app/`.

### It takes too long

- At the start, vein says how many requests it plans. `-mw 2000` keeps the best words of each folder.
- `-ew seclists` leaves out the long downloaded lists.
- `-mt 30m` stops after half an hour, and `-resume` continues.
- Raise `-rl` and `-c` only if the target can take it.

### "is rate limiting (429)" or "started blocking requests"

vein slows down or waits by itself. If it keeps happening, start slower: `-rl 10 -c 2`.

### "refused its front page and ... requests"

The target refused nearly everything, so the scan can't tell what exists there. Run the command that vein prints with `-resume` later, more slowly (`-rl 5 -c 1`), from another address, or with your browser's cookies (`-H "Cookie: ..."`).

### "wants a login for its front page" or "looks like a login"

The target shows nothing without a login, so the scan can't tell what exists there. Start a new scan with one: `-H "Authorization: ..."` or your browser's `-H "Cookie: ..."`, and `-vc` so that nobody on the way can read it. Don't use `-resume` for this, since it skips paths that were already answered.

### Too many results that look alike

- Hide them by status, size or words: `-fc 403`, `-fl 1234`, `-fwc 87`.
- Or name one of them: `-fsim /that/page`.

### "Could not connect"

- Check the address in a browser. With a port, write it out: `-u http://example.com:8080`.
- With `-vc`, a bad certificate is refused. Leave it out if you trust the host.
- Slow hosts need a longer `-timeout`.

### "Could not install wordlists and signatures"

vein goes on with its built-in lists. If you need a proxy to reach GitHub, set `https_proxy`. `-duc` skips the attempt.

### It crashed

The last progress is in `~/.config/vein/resume`, if the scan ran for more than 30 seconds. Continue with `-resume`, and [report it](https://github.com/NightRang3r/vein/issues) with the text that starts with `blood trap`. Remove names of targets first.
