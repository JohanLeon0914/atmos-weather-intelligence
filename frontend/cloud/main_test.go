package main

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"testing/fstest"
	"time"
)

func TestBackendTransportUsesHTTP1WithHTTP2CapableTLS(t *testing.T) {
	upstream := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Proto != "HTTP/1.1" || r.TLS.NegotiatedProtocol != "http/1.1" {
			t.Errorf("upstream protocol = %s, negotiated = %q", r.Proto, r.TLS.NegotiatedProtocol)
		}
		w.WriteHeader(http.StatusNoContent)
	}))
	upstream.EnableHTTP2 = true
	upstream.TLS = &tls.Config{NextProtos: []string{"h2", "http/1.1"}}
	upstream.StartTLS()
	defer upstream.Close()

	transport := backendTransport()
	defer transport.CloseIdleConnections()
	transport.TLSClientConfig.RootCAs = x509.NewCertPool()
	transport.TLSClientConfig.RootCAs.AddCert(upstream.Certificate())
	response, err := (&http.Client{Transport: transport, Timeout: 2 * time.Second}).Get(upstream.URL)
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusNoContent {
		t.Errorf("upstream returned %d, want 204", response.StatusCode)
	}
}

func TestGatewayAuthenticatesRequestsAndProxiesUpgrade(t *testing.T) {
	const user, pass = "reviewer", "test-password-not-for-production"
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer test-id-token" || r.Header.Get("X-Serverless-Authorization") != "" ||
			r.Header.Get("X-Forwarded-Proto") != "https" {
			t.Errorf("unexpected upstream authentication or forwarding headers")
		}
		if r.URL.Path != "/ws/weather/" {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		if r.Header.Get("Origin") != "https://assessment.test" || r.Header.Get("Upgrade") != "websocket" {
			t.Errorf("origin or upgrade missing upstream")
		}
		conn, rw, err := w.(http.Hijacker).Hijack()
		if err != nil {
			t.Error(err)
			return
		}
		defer conn.Close()
		fmt.Fprint(rw, "HTTP/1.1 101 Switching Protocols\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n\r\n")
		rw.Flush()
	}))
	defer upstream.Close()
	target, _ := url.Parse(upstream.URL)
	handler := gateway(target, credentials{user, pass}, http.FS(fstest.MapFS{
		"index.html": {Data: []byte("ATMOS")},
	}), func(context.Context) (string, error) { return "test-id-token", nil }, "https")
	for _, path := range []string{"/", "/api/v1/cities/", "/health/live/", "/ws/weather/"} {
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, httptest.NewRequest("GET", path, nil))
		if w.Code != 401 || w.Header().Get("WWW-Authenticate") == "" {
			t.Errorf("missing auth challenge for %s", path)
		}
	}
	for path, expected := range map[string]int{"/": 200, "/api/v1/cities/": 204, "/api/v1/../admin/": 400} {
		w, r := httptest.NewRecorder(), httptest.NewRequest("GET", path, nil)
		r.SetBasicAuth(user, pass)
		r.Header.Set("X-Serverless-Authorization", "caller-provided")
		r.Header.Set("X-Forwarded-Proto", "http")
		handler.ServeHTTP(w, r)
		if w.Code != expected {
			t.Errorf("%s returned %d, want %d", path, w.Code, expected)
		}
	}
	w := httptest.NewRecorder()
	mutation := httptest.NewRequest("POST", "https://assessment.test/api/v1/weather/refresh/", nil)
	mutation.SetBasicAuth(user, pass)
	mutation.Header.Set("Origin", "https://other.test")
	handler.ServeHTTP(w, mutation)
	if w.Code != 403 {
		t.Errorf("cross-origin mutation returned %d", w.Code)
	}
	front := httptest.NewServer(handler)
	defer front.Close()
	conn, err := net.DialTimeout("tcp", strings.TrimPrefix(front.URL, "http://"), 2*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	conn.SetDeadline(time.Now().Add(2 * time.Second))
	r, _ := http.NewRequest("GET", front.URL+"/ws/weather/", nil)
	r.SetBasicAuth(user, pass)
	r.Host = "assessment.test"
	r.Header.Set("Connection", "Upgrade")
	r.Header.Set("Upgrade", "websocket")
	r.Header.Set("Origin", "https://assessment.test")
	if err := r.Write(conn); err != nil {
		t.Fatal(err)
	}
	buf := make([]byte, 512)
	n, err := conn.Read(buf)
	if err != nil || !strings.HasPrefix(string(buf[:n]), "HTTP/1.1 101") {
		t.Fatalf("WebSocket upgrade failed: %s (%v)", buf[:n], err)
	}
}
