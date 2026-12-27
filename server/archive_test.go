package main

import (
	"archive/zip"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestGameArchive(t *testing.T) {
	path := filepath.Join(t.TempDir(), "test.pyz")
	file, err := os.Create(path)
	mustSSH(t, err)
	z := zip.NewWriter(file)
	for name, data := range map[string]string{
		"__main__.py": "import example; example.show()",
		"example/__init__.py": `
from importlib.resources import files
import sys
def show():
    assert __file__.endswith(".pyc")
    assert sys.argv[1:] == []
    print(files("example").joinpath("hello.txt").read_text(), flush=True)
`,
		"example/hello.txt":    "hello",
		"example/__init__.pyc": "stale",
	} {
		w, err := z.Create(name)
		mustSSH(t, err)
		_, err = io.WriteString(w, data)
		mustSSH(t, err)
	}
	mustSSH(t, z.Close())
	mustSSH(t, file.Close())
	t.Setenv("BOREDOM_HISTORY", "")
	a := startArchive(t, nil, 0, defaultLimits.conns, defaultLimits.connsPerIP, path)
	if a.game.compiled == nil || a.game.historyPath() != filepath.Join(filepath.Dir(path), ".archive", "answers.db") {
		t.Fatal("missing compiled archive or incorrect default history")
	}
	if _, err := a.game.compiled.WriteAt([]byte("x"), 0); err == nil {
		t.Fatal("compiled game is writable")
	}
	info, err := a.game.compiled.Stat()
	mustSSH(t, err)
	compiled, err := zip.NewReader(a.game.compiled, info.Size())
	mustSSH(t, err)
	seen := make(map[string]bool)
	for _, entry := range compiled.File {
		if seen[entry.Name] {
			t.Fatalf("duplicate module %s", entry.Name)
		}
		seen[entry.Name] = true
	}
	mustSSH(t, os.Remove(path))
	for range 2 {
		p := openProbe(t, a.connect(t))
		out, err := io.ReadAll(p.out)
		mustSSH(t, err)
		if strings.TrimSpace(string(out)) != "hello" {
			t.Fatalf("game: %q", out)
		}
		mustSSH(t, p.Wait())
	}
}
