package main

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestInvalidRESTRequests(t *testing.T) {
	server := (&application{}).routes()
	for _, test := range []struct{ method, path, body string }{
		{http.MethodGet, "/api/warehouses/-1", ""},
		{http.MethodGet, "/api/simulations/abc", ""},
		{http.MethodPost, "/api/simulations", "{\"warehouse_id\":0}"},
		{http.MethodPost, "/api/simulations", "{"},
		{http.MethodPost, "/api/simulations/0/stop", ""},
	} {
		t.Run(test.method+" "+test.path+" "+test.body, func(t *testing.T) {
			req := httptest.NewRequest(test.method, test.path, strings.NewReader(test.body))
			response := httptest.NewRecorder()
			server.ServeHTTP(response, req)
			if response.Code != http.StatusBadRequest {
				t.Fatalf("status = %d, want 400", response.Code)
			}
		})
	}
}
