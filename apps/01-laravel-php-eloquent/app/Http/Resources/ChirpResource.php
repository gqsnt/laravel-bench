<?php
declare(strict_types=1);

namespace App\Http\Resources;

use Contract;
use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

final class ChirpResource extends JsonResource
{
    public static $wrap = null;

    public function toArray(Request $request): array
    {
        return [
            'id' => $this->id,
            'body' => $this->body,
            'created_at' => Contract::timestamp($this->created_at),
            'author' => [
                'id' => $this->author->id,
                'name' => $this->author->name,
                'handle' => $this->author->handle,
            ],
        ];
    }
}
