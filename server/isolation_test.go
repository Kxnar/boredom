package main

import (
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestGameFileAccess(t *testing.T) {
	abi, err := landlockVersion()
	mustSSH(t, err)
	if abi == 0 {
		t.Skip("Landlock unavailable")
	}
	a := startArcade(t, nil, 0)
	dir := filepath.Dir(a.game.archive)
	mustSSH(t, os.WriteFile(filepath.Join(dir, "unrelated"), []byte("test fixture"), 0600))
	mustSSH(t, os.WriteFile(filepath.Join(dir, "history.db"), []byte("history"), 0600))
	const check = `
import os, pathlib
history = pathlib.Path(os.environ["BOREDOM_HISTORY"])
assert history.read_text() == "history"
pathlib.Path("settings").write_text("ok")
for path, mode in [(history, "a"), (history.with_name("unrelated"), "r"),
                   (history.with_name("outside"), "w")]:
    try:
        open(path, mode).close()
    except PermissionError:
        continue
    print("unexpected file access", flush=True)
    break
else:
    print("ok", flush=True)
`
	mustSSH(t, os.WriteFile(a.game.archive, []byte(check), 0600))
	for range 2 {
		p := openProbe(t, a.connect(t))
		out, err := io.ReadAll(p.out)
		mustSSH(t, err)
		if strings.TrimSpace(string(out)) != "ok" {
			t.Fatalf("isolation probe: %q", out)
		}
		mustSSH(t, p.Wait())
	}
}

func TestGameResourceLimits(t *testing.T) {
	a := startArcade(t, nil, 0)
	const check = `
import resource
for what, cap in ((resource.RLIMIT_AS, 256 << 20), (resource.RLIMIT_CPU, 300),
                  (resource.RLIMIT_CORE, 0), (resource.RLIMIT_NOFILE, 128)):
    soft, hard = resource.getrlimit(what)
    assert 0 <= soft <= hard <= cap, (what, soft, hard)
print("ok", flush=True)
`
	mustSSH(t, os.WriteFile(a.game.archive, []byte(check), 0600))
	p := openProbe(t, a.connect(t))
	out, err := io.ReadAll(p.out)
	mustSSH(t, err)
	if strings.TrimSpace(string(out)) != "ok" {
		t.Fatalf("resource probe: %q", out)
	}
	mustSSH(t, p.Wait())
}
