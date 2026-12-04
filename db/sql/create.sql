WITH ins AS (
    INSERT INTO chirps (author_id, body)
    VALUES ($1, $2)
    RETURNING id, author_id, body, created_at
)
SELECT ins.id, ins.body, ins.created_at, a.id AS author_id, a.name AS author_name, a.handle AS author_handle
FROM ins
JOIN authors a ON a.id = ins.author_id;
