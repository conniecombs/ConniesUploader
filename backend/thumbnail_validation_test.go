package main

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"testing"
	"time"
)

// thumbEvents runs one generate_thumb job and returns its events, failing the
// test if the handler does not return promptly.
func thumbEvents(t *testing.T, path string) []OutputEvent {
	t.Helper()
	done := make(chan []OutputEvent, 1)
	go func() {
		done <- captureSidecarEvents(t, func() {
			handleGenerateThumb(JobRequest{ID: "thumb", Action: "generate_thumb", Files: []string{path},
				Config: map[string]string{"width": "100"}})
		})
	}()
	select {
	case events := <-done:
		return events
	case <-time.After(5 * time.Second):
		t.Fatal("thumbnail handler did not return")
		return nil
	}
}

func requireInvalidFileError(t *testing.T, events []OutputEvent) {
	t.Helper()
	for _, event := range events {
		if event.Type == "error" && strings.HasPrefix(event.Msg, "Invalid file") {
			return
		}
		if event.Type == "data" {
			t.Fatalf("a thumbnail was generated: %+v", event)
		}
	}
	t.Fatalf("no invalid-file error in %+v", events)
}

func TestThumbnailRejectsAPathWithParentComponents(t *testing.T) {
	dir := t.TempDir()
	if err := createTestImage(filepath.Join(dir, "a.jpg")); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(dir, "sub"), 0o755); err != nil {
		t.Fatal(err)
	}
	requireInvalidFileError(t, thumbEvents(t, filepath.Join(dir, "sub")+string(filepath.Separator)+".."+string(filepath.Separator)+"a.jpg"))
}

func TestThumbnailRejectsANamedPipeInsteadOfBlockingOnIt(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("named pipes are created differently on Windows")
	}
	fifo := filepath.Join(t.TempDir(), "pipe.jpg")
	if err := syscall.Mkfifo(fifo, 0o600); err != nil {
		t.Skipf("cannot create a FIFO here: %v", err)
	}
	requireInvalidFileError(t, thumbEvents(t, fifo))
}

func TestThumbnailStillWorksForARegularImage(t *testing.T) {
	path := filepath.Join(t.TempDir(), "ok.jpg")
	if err := createTestImage(path); err != nil {
		t.Fatal(err)
	}
	for _, event := range thumbEvents(t, path) {
		if event.Type == "error" {
			t.Fatalf("unexpected error: %+v", event)
		}
	}
}
