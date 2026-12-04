package main

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net/http"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"

	"github.com/gqsnt/laravel-bench/apps/shared/chirps"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/pgxpool"
)

type server struct {
	pool                         *pgxpool.Pool
	feed, cursor, detail, create string
}

func main() {
	if err := run(); err != nil {
		log.Fatal(err)
	}
}

func run() error {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	config, err := pgxpool.ParseConfig(os.Getenv("DATABASE_URL"))
	if err != nil {
		return err
	}
	config.MaxConns = 20
	pool, err := pgxpool.NewWithConfig(ctx, config)
	if err != nil {
		return err
	}
	defer pool.Close()

	api := server{pool: pool}
	for _, query := range []struct {
		name string
		dst  *string
	}{{"feed", &api.feed}, {"feed_cursor", &api.cursor}, {"detail", &api.detail}, {"create", &api.create}} {
		sql, err := os.ReadFile("../../db/sql/" + query.name + ".sql")
		if err != nil {
			return err
		}
		*query.dst = string(sql)
	}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", func(w http.ResponseWriter, _ *http.Request) {
		respond(w, http.StatusOK, struct {
			OK bool `json:"ok"`
		}{true})
	})
	mux.HandleFunc("GET /api/v1/chirps", api.index)
	mux.HandleFunc("GET /api/v1/chirps/{id}", api.show)
	mux.HandleFunc("POST /api/v1/chirps", api.store)
	httpServer := &http.Server{Addr: "127.0.0.1:8080", Handler: mux, ReadHeaderTimeout: 5 * time.Second}

	done := make(chan error, 1)
	go func() { done <- httpServer.ListenAndServe() }()
	select {
	case err := <-done:
		return err
	case <-ctx.Done():
		shutdown, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		return httpServer.Shutdown(shutdown)
	}
}

func (s server) index(w http.ResponseWriter, r *http.Request) {
	query := r.URL.Query()
	limit := chirps.Limit(query.Get("limit"))
	cursor := chirps.ID(query.Get("cursor"))
	sql, args := s.feed, []any{limit + 1}
	if cursor != 0 {
		sql, args = s.cursor, []any{cursor, limit + 1}
	}
	rows, err := s.pool.Query(r.Context(), sql, args...)
	if err != nil {
		databaseError(w, err)
		return
	}
	defer rows.Close()

	items := make([]chirps.Item, 0, limit+1)
	for rows.Next() {
		item, err := readItem(rows)
		if err != nil {
			databaseError(w, err)
			return
		}
		items = append(items, item)
	}
	if err := rows.Err(); err != nil {
		databaseError(w, err)
		return
	}
	respond(w, http.StatusOK, chirps.Paginate(items, limit))
}

func (s server) show(w http.ResponseWriter, r *http.Request) {
	id := chirps.ID(r.PathValue("id"))
	if id == 0 {
		respondError(w, http.StatusNotFound, "not_found")
		return
	}
	item, err := readItem(s.pool.QueryRow(r.Context(), s.detail, id))
	if err != nil {
		databaseError(w, err)
		return
	}
	respond(w, http.StatusOK, item)
}

func (s server) store(w http.ResponseWriter, r *http.Request) {
	var input struct {
		AuthorID int64  `json:"author_id"`
		Body     string `json:"body"`
	}
	parser := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20))
	if err := parser.Decode(&input); err != nil || parser.Decode(new(any)) != io.EOF {
		respondError(w, http.StatusUnprocessableEntity, "validation")
		return
	}
	input.Body = strings.TrimSpace(input.Body)
	if input.AuthorID <= 0 || !chirps.ValidBody(input.Body) {
		respondError(w, http.StatusUnprocessableEntity, "validation")
		return
	}
	item, err := readItem(s.pool.QueryRow(r.Context(), s.create, input.AuthorID, input.Body))
	if err != nil {
		databaseError(w, err)
		return
	}
	respond(w, http.StatusCreated, item)
}

func readItem(row pgx.Row) (chirps.Item, error) {
	var item chirps.Item
	var createdAt time.Time
	err := row.Scan(&item.ID, &item.Body, &createdAt, &item.Author.ID, &item.Author.Name, &item.Author.Handle)
	item.CreatedAt = chirps.Timestamp(createdAt)
	return item, err
}

func respond(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	if err := json.NewEncoder(w).Encode(value); err != nil {
		log.Print(err)
	}
}

func respondError(w http.ResponseWriter, status int, message string) {
	respond(w, status, map[string]string{"error": message})
}

func databaseError(w http.ResponseWriter, err error) {
	var pgError *pgconn.PgError
	switch {
	case errors.Is(err, pgx.ErrNoRows):
		respondError(w, http.StatusNotFound, "not_found")
	case errors.As(err, &pgError) && pgError.Code == "23503":
		respondError(w, http.StatusUnprocessableEntity, "validation")
	default:
		log.Print(err)
		respondError(w, http.StatusInternalServerError, "server_error")
	}
}
