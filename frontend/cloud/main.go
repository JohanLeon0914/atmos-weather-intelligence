package main

import (
	"context"
	"crypto/sha256"
	"crypto/subtle"
	"crypto/tls"
	"encoding/base64"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"path"
	"strings"
	"sync"
	"time"
)

const metadataIdentity = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity"

type credentials struct {
	Username string `json:"username"`
	Password string `json:"password"`
}

type identity struct {
	mu       sync.Mutex
	token    string
	expiry   time.Time
	audience string
	client   *http.Client
}

func (i *identity) get(ctx context.Context) (string, error) {
	i.mu.Lock()
	defer i.mu.Unlock()
	if time.Until(i.expiry) > 2*time.Minute {
		return i.token, nil
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet,
		metadataIdentity+"?"+url.Values{"audience": {i.audience}}.Encode(), nil)
	if err != nil {
		return "", err
	}
	req.Header.Set("Metadata-Flavor", "Google")
	res, err := i.client.Do(req)
	if err != nil {
		return "", err
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK || res.Header.Get("Metadata-Flavor") != "Google" {
		return "", errors.New("metadata identity unavailable")
	}
	raw, err := io.ReadAll(io.LimitReader(res.Body, 16*1024))
	if err != nil {
		return "", err
	}
	token := strings.TrimSpace(string(raw))
	parts := strings.Split(token, ".")
	if len(parts) != 3 {
		return "", errors.New("invalid metadata token")
	}
	claims, err := base64.RawURLEncoding.DecodeString(parts[1])
	if err != nil {
		return "", err
	}
	var parsed struct {
		Exp int64 `json:"exp"`
	}
	if json.Unmarshal(claims, &parsed) != nil || time.Until(time.Unix(parsed.Exp, 0)) <= time.Minute {
		return "", errors.New("invalid metadata token expiration")
	}
	i.token, i.expiry = token, time.Unix(parsed.Exp, 0)
	return token, nil
}

type contextKey struct{}

func backendTransport() *http.Transport {
	transport := http.DefaultTransport.(*http.Transport).Clone()
	transport.Proxy = nil
	transport.ForceAttemptHTTP2 = false
	transport.Protocols = new(http.Protocols)
	transport.Protocols.SetHTTP1(true)
	// Clone can inherit the default HTTP/2 TLS offer. Offer only HTTP/1.1 for Upgrade.
	transport.TLSClientConfig = &tls.Config{
		MinVersion: tls.VersionTLS12,
		NextProtos: []string{"http/1.1"},
	}
	transport.ResponseHeaderTimeout = 90 * time.Second
	return transport
}

func gateway(target *url.URL, access credentials, static http.FileSystem, token func(context.Context) (string, error), scheme string) http.Handler {
	proxy := &httputil.ReverseProxy{
		Transport: backendTransport(),
		Rewrite: func(req *httputil.ProxyRequest) {
			req.SetURL(target)
			req.Out.Header.Del("Authorization")
			req.Out.Header.Del("X-Serverless-Authorization")
			req.Out.Header.Set("Authorization", "Bearer "+req.In.Context().Value(contextKey{}).(string))
			req.Out.Header.Set("X-Forwarded-Proto", "https")
		},
		ModifyResponse: func(res *http.Response) error {
			res.Header.Set("Cache-Control", "private, no-store")
			return nil
		},
		ErrorHandler: func(w http.ResponseWriter, _ *http.Request, err error) {
			// Report error types only. Transport errors can contain URLs or request details.
			log.Printf("backend_proxy_unavailable category=%s type=%T cause=%T", transportFailure(err), err, errors.Unwrap(err))
			http.Error(w, "Backend temporarily unavailable", http.StatusBadGateway)
		},
	}
	files := http.FileServer(static)
	usernameHash, passwordHash := sha256.Sum256([]byte(access.Username)), sha256.Sum256([]byte(access.Password))
	return http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		w.Header().Set("Cache-Control", "private, no-store")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("X-Frame-Options", "DENY")
		user, pass, ok := req.BasicAuth()
		userHash, passHash := sha256.Sum256([]byte(user)), sha256.Sum256([]byte(pass))
		match := subtle.ConstantTimeCompare(userHash[:], usernameHash[:]) &
			subtle.ConstantTimeCompare(passHash[:], passwordHash[:])
		if !ok || match != 1 {
			w.Header().Set("WWW-Authenticate", `Basic realm="ATMOS Assessment", charset="UTF-8"`)
			http.Error(w, "Assessment credentials required", http.StatusUnauthorized)
			return
		}
		clean := path.Clean("/" + req.URL.Path)
		if req.URL.Path != clean && req.URL.Path != clean+"/" {
			http.Error(w, "Invalid request path", http.StatusBadRequest)
			return
		}
		if strings.HasPrefix(req.URL.Path, "/api/v1/") || strings.HasPrefix(req.URL.Path, "/health/") || req.URL.Path == "/ws/weather/" {
			site := req.Header.Get("Sec-Fetch-Site")
			unsafe := req.Method != http.MethodGet && req.Method != http.MethodHead
			requiresOrigin := unsafe || req.URL.Path == "/ws/weather/"
			if (site != "" && site != "same-origin" && site != "none") ||
				(requiresOrigin && req.Header.Get("Origin") != scheme+"://"+req.Host) {
				http.Error(w, "Origin not allowed", http.StatusForbidden)
				return
			}
			value, err := token(req.Context())
			if err != nil {
				log.Print("backend_identity_unavailable")
				http.Error(w, "Backend temporarily unavailable", http.StatusBadGateway)
				return
			}
			proxy.ServeHTTP(w, req.WithContext(context.WithValue(req.Context(), contextKey{}, value)))
			return
		}
		if req.Method != "GET" && req.Method != "HEAD" {
			http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
			return
		}
		if clean == "/" || strings.HasPrefix(clean, "/assets/") ||
			(clean == req.URL.Path && path.Ext(clean) != "") {
			files.ServeHTTP(w, req)
			return
		}
		index, err := static.Open("/index.html")
		if err != nil {
			http.NotFound(w, req)
			return
		}
		defer index.Close()
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		http.ServeContent(w, req, "index.html", time.Time{}, index)
	})
}

func transportFailure(err error) string {
	message := err.Error()
	switch {
	case errors.Is(err, io.EOF), errors.Is(err, io.ErrUnexpectedEOF):
		return "eof"
	case strings.Contains(message, "ContentLength"), strings.Contains(message, "Content-Length"):
		return "content_length"
	case strings.Contains(message, "closed Body"):
		return "closed_body"
	case strings.Contains(message, "transfer encoding"):
		return "transfer_encoding"
	case strings.Contains(message, "malformed HTTP"), strings.Contains(message, "malformed MIME"):
		return "malformed_upstream"
	case strings.Contains(message, "header"), strings.Contains(message, "Trailer"):
		return "header"
	case strings.Contains(message, "x509"), strings.Contains(message, "tls:"):
		return "tls"
	default:
		return "other"
	}
}

func main() {
	target, err := url.Parse(os.Getenv("ATMOS_BACKEND_URL"))
	if err != nil || target.Scheme != "https" || !strings.HasSuffix(target.Host, ".run.app") ||
		target.User != nil || target.Path != "" || target.RawQuery != "" || target.Fragment != "" {
		log.Fatal("invalid backend service URL")
	}
	var access credentials
	if json.Unmarshal([]byte(os.Getenv("ATMOS_ASSESSMENT_ACCESS")), &access) != nil ||
		access.Username == "" || strings.Contains(access.Username, ":") || len(access.Password) < 16 {
		log.Fatal("invalid assessment access configuration")
	}
	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}
	id := &identity{audience: target.String(), client: &http.Client{
		Timeout:       4 * time.Second,
		CheckRedirect: func(_ *http.Request, _ []*http.Request) error { return http.ErrUseLastResponse },
	}}
	server := &http.Server{Addr: ":" + port, Handler: gateway(target, access, http.Dir("dist"), id.get, "https"),
		ReadHeaderTimeout: 5 * time.Second, IdleTimeout: 75 * time.Second, MaxHeaderBytes: 32 * 1024}
	log.Fatal(server.ListenAndServe())
}
