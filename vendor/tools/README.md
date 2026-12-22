What Retro Shelf unpacks discs with, inside the downloads.

- `nodtool` (RVZ and WIA): release v2.0.0-alpha.12 of
  https://github.com/encounter/nod, as published there; on the Mac the arm64
  and x86_64 files joined with lipo. MIT or Apache-2.0. Needs macOS 12.
- `nkit2iso` (NKit): github.com/DonMikone/nkit2iso v0.1.0 by Mike Kremer, MIT.
  Its repository is gone, so this is built from the source the Go module
  proxy keeps, which sum.golang.org vouches for
  (h1:v9FrVhD55y/NUWpNhv4P09EYIQW61mqTQY8JLdfNElc=), with Go 1.24, for macOS 11:

      go mod download github.com/DonMikone/nkit2iso@v0.1.0   # copy it, set "go 1.24" in go.mod
      CGO_ENABLED=0 GOOS=darwin GOARCH=arm64 go build -trimpath -ldflags "-s -w"   # and amd64; windows/amd64
