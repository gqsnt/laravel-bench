<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

final class Chirp extends Model
{
    const UPDATED_AT = null;

    protected $fillable = ['author_id', 'body'];

    public function author(): BelongsTo
    {
        return $this->belongsTo(Author::class);
    }
}
