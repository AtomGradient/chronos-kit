package node

import (
	"context"
	"io"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	chronos "github.com/AtomGradient/Chronos/core/sdks/go"
)

func TestStrictLocalInput(t *testing.T) {
	for _, raw := range []string{`{"op":"status","op":"learn"}`, `{"op":"status","extra":1}`, `{"op":"plan","query":{"RouteMode":B125}}`, `{"op":"plan","query":{"RouteMode":-21.5}}`, `{"op":"plan","query":{"RouteMode":021.5}}`, `{"op":"plan","query":{"RouteMode":21.}}`, `{"op":"status"} {}`, "{\"op\":\"\xff\"}"} {
		var q Request
		if Decode([]byte(raw), &q) == nil {
			t.Fatalf("accepted malformed request")
		}
	}
	for _, badInterval := range []string{"B125", "-21.5", "021.5", "21."} {
		var cfg Config
		raw := `{"state_dir":"s","contract_file":"c","projection_key":"p","sketch_key":"k","owner_key":"o","cloud":{"origin":"http://127.0.0.1:1","project":{"signing_key_file":"sk","platform_keyring_file":"kr","sdk_version":"1","platform":"darwin","auto_renew_interval_seconds":` + badInterval + `}}}`
		if Decode([]byte(raw), &cfg) == nil {
			t.Fatalf("accepted malformed auto_renew_interval_seconds %s", badInterval)
		}
	}
	var q Request
	if Decode([]byte(`{"id":"a","op":"status"}`), &q) != nil || q.Op != "status" {
		t.Fatal("valid request rejected")
	}
}

func TestOpenCloudRejectsInvalidAutoRenewInterval(t *testing.T) {
	for _, bad := range []int64{-1, -21, maxAutoRenewIntervalSeconds + 1} {
		n := &Node{}
		err := n.openCloud(Config{
			StateDir: t.TempDir(),
			Cloud: &CloudConfig{
				Origin: "http://127.0.0.1:8787",
				Project: &ProjectConfig{
					SigningKeyFile:           "sk",
					KeyringFile:              "kr",
					AutoRenewIntervalSeconds: bad,
				},
			},
		}, func(s string) string { return s })
		if err != ErrInput {
			t.Fatalf("want ErrInput for interval %d, got %v", bad, err)
		}
	}
}

type startedWriter struct {
	*io.PipeWriter
	started chan struct{}
}

func (w *startedWriter) Write(p []byte) (int, error) {
	close(w.started)
	return w.PipeWriter.Write(p)
}

func TestCancellationUnblocksOutput(t *testing.T) {
	r, w := io.Pipe()
	defer r.Close()
	out := &startedWriter{w, make(chan struct{})}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	done := make(chan error, 1)
	n := &Node{}
	go func() { done <- n.Serve(ctx, io.NopCloser(strings.NewReader("{\"op\":\"unknown\"}\n")), out) }()
	select {
	case <-out.started:
	case <-time.After(time.Second):
		t.Fatal("output did not start")
	}
	cancel()
	select {
	case err := <-done:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(time.Second):
		t.Fatal("cancel left output blocked")
	}
}

func TestCancellationUnblocksInput(t *testing.T) {
	r, w := io.Pipe()
	defer w.Close()
	ctx, cancel := context.WithCancel(context.Background())
	finished := make(chan error, 1)
	// No input reaches a native call in this lifecycle-only regression.
	n := &Node{}
	go func() { finished <- n.Serve(ctx, r, io.Discard) }()
	cancel()
	select {
	case err := <-finished:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(time.Second):
		t.Fatal("cancel left input blocked")
	}
}

type fakeLeaseClient struct {
	mu         sync.Mutex
	checks     int
	renews     int
	closed     bool
	checkFn    func(call int) (chronos.LeaseStatus, error)
	renewFn    func(ctx context.Context, call int) (chronos.LeaseStatus, error)
	onRenewed  chan int
	onCheckHit chan int
}

func (f *fakeLeaseClient) Activate(context.Context, chronos.ModelArtifact, chronos.Admission, time.Time) (chronos.LeaseStatus, error) {
	return chronos.LeaseStatus{ValidOffline: true}, nil
}

func (f *fakeLeaseClient) Check(chronos.ModelArtifact, time.Time) (chronos.LeaseStatus, error) {
	f.mu.Lock()
	f.checks++
	call := f.checks
	fn := f.checkFn
	ch := f.onCheckHit
	f.mu.Unlock()
	if ch != nil {
		select {
		case ch <- call:
		default:
		}
	}
	return fn(call)
}

func (f *fakeLeaseClient) Renew(ctx context.Context, _ chronos.ModelArtifact, _ time.Time) (chronos.LeaseStatus, error) {
	f.mu.Lock()
	f.renews++
	call := f.renews
	fn := f.renewFn
	ch := f.onRenewed
	f.mu.Unlock()
	st, err := fn(ctx, call)
	if ch != nil {
		select {
		case ch <- call:
		default:
		}
	}
	return st, err
}

func (f *fakeLeaseClient) Close() {
	f.mu.Lock()
	f.closed = true
	f.mu.Unlock()
}

func (f *fakeLeaseClient) counts() (checks, renews int) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.checks, f.renews
}

func TestAutoLeaseRenewWindowTransientRetryAndGracefulShutdown(t *testing.T) {
	var due atomic.Bool
	fake := &fakeLeaseClient{
		onRenewed:  make(chan int, 8),
		onCheckHit: make(chan int, 8),
		checkFn: func(call int) (chronos.LeaseStatus, error) {
			if call == 1 {
				// Pre-activation (-404) must keep polling without calling Renew.
				return chronos.LeaseStatus{}, &chronos.NativeError{Operation: "check", Code: -404}
			}
			return chronos.LeaseStatus{ValidOffline: true, RenewalDue: due.Load()}, nil
		},
		renewFn: func(_ context.Context, call int) (chronos.LeaseStatus, error) {
			if call == 1 {
				// Transient outage must be retried on next tick.
				return chronos.LeaseStatus{}, chronos.ErrCloudUnavailable
			}
			due.Store(false)
			return chronos.LeaseStatus{ValidOffline: true, RenewalDue: false}, nil
		},
	}

	n := &Node{
		cloud: nodeCloud{
			lease:         fake,
			renewInterval: 8 * time.Millisecond,
			project: ProjectConfig{
				Model: chronos.ModelArtifact{
					ReleaseID: "rls_0123456789abcdefghij",
					ModelID:   "org/model",
					SHA256:    strings.Repeat("a", 64),
				},
			},
		},
	}

	r, w := io.Pipe()
	defer w.Close()
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() { done <- n.Serve(ctx, r, io.Discard) }()

	// Wait for at least 3 checks while RenewalDue == false -> zero Renew calls!
	for i := 0; i < 3; i++ {
		select {
		case <-fake.onCheckHit:
		case <-time.After(time.Second):
			t.Fatal("background lease check did not tick")
		}
	}
	if _, renews := fake.counts(); renews != 0 {
		t.Fatalf("unexpected Renew before renewal window: %d", renews)
	}

	// Enter renewal window -> call 1 fails transiently, call 2 succeeds and clears due!
	due.Store(true)
	for want := 1; want <= 2; want++ {
		select {
		case got := <-fake.onRenewed:
			if got != want {
				t.Fatalf("renew sequence mismatch: got %d want %d", got, want)
			}
		case <-time.After(time.Second):
			t.Fatalf("timed out waiting for auto Renew #%d", want)
		}
	}

	cancel()
	select {
	case err := <-done:
		if err != nil {
			t.Fatalf("Serve returned error on shutdown: %v", err)
		}
	case <-time.After(time.Second):
		t.Fatal("Serve did not exit cleanly after cancellation")
	}
	n.Close()
}

func TestAutoLeaseRenewRevocationStopsFailClosed(t *testing.T) {
	for _, tc := range []struct {
		name     string
		checkErr error
		renewErr error
	}{
		{
			name:     "cloud_revoked_403",
			checkErr: nil,
			renewErr: &chronos.CloudError{Status: 403, Revoked: true},
		},
		{
			name:     "persisted_store_revocation_minus_403",
			checkErr: &chronos.NativeError{Operation: "check", Code: -403},
			renewErr: &chronos.NativeError{Operation: "binding", Code: -403},
		},
	} {
		t.Run(tc.name, func(t *testing.T) {
			fake := &fakeLeaseClient{
				onRenewed: make(chan int, 4),
				checkFn: func(int) (chronos.LeaseStatus, error) {
					if tc.checkErr != nil {
						return chronos.LeaseStatus{}, tc.checkErr
					}
					return chronos.LeaseStatus{ValidOffline: true, RenewalDue: true}, nil
				},
				renewFn: func(context.Context, int) (chronos.LeaseStatus, error) {
					return chronos.LeaseStatus{}, tc.renewErr
				},
			}
			n := &Node{
				cloud: nodeCloud{
					lease:         fake,
					renewInterval: 5 * time.Millisecond,
				},
			}
			r, w := io.Pipe()
			defer w.Close()
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			done := make(chan error, 1)
			go func() { done <- n.Serve(ctx, r, io.Discard) }()

			select {
			case <-fake.onRenewed:
			case <-time.After(time.Second):
				t.Fatal("expected initial Renew call before revocation latch")
			}
			// Wait multiple intervals to prove zero additional Check/Renew calls happen after revocation!
			time.Sleep(35 * time.Millisecond)
			checks, renews := fake.counts()
			if checks != 1 || renews != 1 {
				t.Fatalf("revoked grant did not stop fail-closed: checks=%d renews=%d", checks, renews)
			}
			n.mu.Lock()
			revoked := n.cloud.leaseRevoked
			n.mu.Unlock()
			if !revoked {
				t.Fatal("expected leaseRevoked latch to be true")
			}

			cancel()
			if err := <-done; err != nil {
				t.Fatal(err)
			}
			n.Close()
		})
	}
}

func TestCloseCancelsInFlightAutoRenewWithoutDeadlock(t *testing.T) {
	entered := make(chan struct{})
	fake := &fakeLeaseClient{
		checkFn: func(int) (chronos.LeaseStatus, error) {
			return chronos.LeaseStatus{ValidOffline: true, RenewalDue: true}, nil
		},
		renewFn: func(ctx context.Context, _ int) (chronos.LeaseStatus, error) {
			close(entered)
			<-ctx.Done()
			return chronos.LeaseStatus{}, ctx.Err()
		},
	}
	n := &Node{
		cloud: nodeCloud{
			lease:         fake,
			renewInterval: 10 * time.Millisecond,
		},
	}
	r, w := io.Pipe()
	defer w.Close()
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	done := make(chan error, 1)
	go func() { done <- n.Serve(ctx, r, io.Discard) }()

	select {
	case <-entered:
	case <-time.After(time.Second):
		t.Fatal("in-flight Renew did not start")
	}

	closedDone := make(chan struct{})
	go func() {
		n.Close()
		close(closedDone)
	}()
	select {
	case <-closedDone:
	case <-time.After(time.Second):
		t.Fatal("Close deadlocked on in-flight background Renew")
	}
	cancel()
	<-done
}
