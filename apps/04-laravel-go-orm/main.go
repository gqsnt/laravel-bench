package main

import (
	laravel "go.laravel.com"

	"github.com/gqsnt/laravel-bench/apps/04-laravel-go-orm/bootstrap"
)

func main() {
	laravel.Run(bootstrap.Options())
}
