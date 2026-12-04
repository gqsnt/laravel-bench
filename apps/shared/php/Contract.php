<?php
declare(strict_types=1);

final class Contract
{
    public static function id(mixed $value): ?int
    {
        if (!is_string($value) || !preg_match('/\A[0-9]+\z/D', $value)) {
            return null;
        }
        $id = filter_var(ltrim($value, '0'), FILTER_VALIDATE_INT);
        return $id !== false && $id > 0 ? $id : null;
    }

    public static function limit(mixed $value): int
    {
        if (!is_string($value) || !preg_match('/\A-?[0-9]+\z/D', $value)) {
            return 20;
        }
        return max(1, min(50, (int) $value));
    }

    public static function trimBody(mixed $body): mixed
    {
        return is_string($body) ? preg_replace('/\A[\p{Z}\x09-\x0D\x{0085}]+|[\p{Z}\x09-\x0D\x{0085}]+\z/u', '', $body) : $body;
    }

    public static function validBody(mixed $body): bool
    {
        return is_string($body) && $body !== '' && !str_contains($body, "\0")
            && mb_strlen($body, 'UTF-8') <= 280;
    }

    public static function page(array $data, int $limit): array
    {
        $more = count($data) > $limit;
        if ($more) {
            array_pop($data);
        }
        return ['data' => $data, 'next_cursor' => $more ? $data[$limit - 1]['id'] : null];
    }

    public static function item(object $row): array
    {
        return [
            'id' => (int) $row->id,
            'body' => $row->body,
            'created_at' => self::timestamp($row->created_at),
            'author' => [
                'id' => (int) $row->author_id,
                'name' => $row->author_name,
                'handle' => $row->author_handle,
            ],
        ];
    }

    public static function timestamp(string|DateTimeInterface $value): string
    {
        $time = is_string($value) ? new DateTimeImmutable($value) : DateTimeImmutable::createFromInterface($value);
        return $time->setTimezone(new DateTimeZone('UTC'))->format('Y-m-d\TH:i:s\Z');
    }

    public static function sql(string $name): string
    {
        static $queries = [];
        return $queries[$name] ??= preg_replace('/\$[1-9][0-9]*/', '?', file_get_contents(__DIR__ . '/../../../db/sql/' . $name . '.sql'));
    }
}
