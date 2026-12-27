package main

import "testing"

func TestReportNeedsAnAcceptedSession(t *testing.T) {
	r := report{Options: options{Rounds: 1}, Outcomes: map[string]int{refused: 1}}
	if !r.failed() {
		t.Fatal("no sessions reached the game")
	}
	r.Outcomes[accepted] = 1
	if r.failed() {
		t.Fatal("a capacity refusal alongside an accepted session is expected")
	}
	r.Outcomes[errored] = 1
	if !r.failed() {
		t.Fatal("an errored session must fail the run")
	}
}
