package models

import "time"

type Author struct {
	ID        int64     `json:"id"`
	Name      string    `json:"name"`
	Handle    string    `json:"handle"`
	CreatedAt time.Time `json:"created_at" db:",default"`
}

type Chirp struct {
	ID        int64     `json:"id"`
	AuthorID  int64     `json:"author_id"`
	Body      string    `json:"body"`
	CreatedAt time.Time `json:"created_at" db:",default"`
	Author    *Author   `json:"author,omitzero" model:"belongs_to"`
}
