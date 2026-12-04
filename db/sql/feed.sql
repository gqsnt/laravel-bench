SELECT c.id, c.body, c.created_at, a.id AS author_id, a.name AS author_name, a.handle AS author_handle
FROM chirps c
JOIN authors a ON a.id = c.author_id
ORDER BY c.id DESC
LIMIT $1;
