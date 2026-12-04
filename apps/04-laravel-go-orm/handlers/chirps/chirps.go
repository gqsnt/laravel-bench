package chirps

import (
	"database/sql"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"strings"

	"github.com/jackc/pgx/v5/pgconn"
	"go.laravel.com/model"
	"go.laravel.com/validation"
	"go.laravel.com/validation/rule"
	"go.laravel.com/web"

	"github.com/gqsnt/laravel-bench/apps/04-laravel-go-orm/models"
	contract "github.com/gqsnt/laravel-bench/apps/shared/chirps"
)

type filters struct {
	Limit  string `json:"limit"`
	Cursor string `json:"cursor"`
}

type storeChirp struct {
	AuthorID int64  `json:"author_id"`
	Body     string `json:"body"`
}

func (f *storeChirp) Rules() validation.Rules {
	return validation.For(f,
		rule.Field(&f.AuthorID, rule.Required, rule.Min(1)),
		rule.Field(&f.Body, rule.Required, rule.Max(280)),
	)
}

func Index(r *web.Request) *web.Response {
	form, err := r.Query[filters]()
	if err != nil {
		return web.Fail(err)
	}
	limit := contract.Limit(form.Limit)
	query := model.Query[models.Chirp]().With("author").OrderByDesc("id").Limit(limit + 1)
	if cursor := contract.ID(form.Cursor); cursor != 0 {
		query = query.Where("id", "<", cursor)
	}
	chirps, err := query.Get(r)
	if err != nil {
		return web.Fail(err)
	}
	items := make([]contract.Item, 0, len(chirps))
	for _, chirp := range chirps {
		items = append(items, item(chirp))
	}
	return web.JSON(contract.Paginate(items, limit))
}

func Show(r *web.Request) *web.Response {
	id := contract.ID(r.PathValue("id"))
	if id == 0 {
		return notFound()
	}
	chirp, err := model.Query[models.Chirp]().With("author").Find(r, id)
	if errors.Is(err, sql.ErrNoRows) {
		return notFound()
	}
	if err != nil {
		return web.Fail(err)
	}
	return web.JSON(item(chirp))
}

func Store(r *web.Request) *web.Response {
	var form storeChirp
	decoder := json.NewDecoder(io.LimitReader(r.Body, 1<<20))
	if err := decoder.Decode(&form); err != nil || decoder.Decode(new(any)) != io.EOF {
		return invalid()
	}
	form.Body = strings.TrimSpace(form.Body)
	failures, err := validation.Validate(r, &form)
	if err != nil {
		return web.Fail(err)
	}
	if len(failures) != 0 || !contract.ValidBody(form.Body) {
		return invalid()
	}
	chirp := models.Chirp{AuthorID: form.AuthorID, Body: form.Body}
	if err := model.Create(r, &chirp); err != nil {
		var pgError *pgconn.PgError
		if errors.As(err, &pgError) && pgError.Code == "23503" {
			return invalid()
		}
		return web.Fail(err)
	}
	if err := model.Load(r, &chirp, "author"); err != nil {
		return web.Fail(err)
	}
	return web.Created(item(chirp))
}

func item(chirp models.Chirp) contract.Item {
	return contract.Item{
		ID: chirp.ID, Body: chirp.Body, CreatedAt: contract.Timestamp(chirp.CreatedAt),
		Author: contract.Author{ID: chirp.Author.ID, Name: chirp.Author.Name, Handle: chirp.Author.Handle},
	}
}

func notFound() *web.Response {
	return web.JSON(map[string]string{"error": "not_found"}).WithStatus(http.StatusNotFound)
}

func invalid() *web.Response {
	return web.JSON(map[string]string{"error": "validation"}).WithStatus(http.StatusUnprocessableEntity)
}
