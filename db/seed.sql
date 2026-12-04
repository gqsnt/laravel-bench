INSERT INTO authors (id, name, handle, created_at)
SELECT g, 'Author ' || g, 'author_' || g,
       TIMESTAMPTZ '2026-01-01 00:00:00+00' + (g * interval '1 second')
FROM generate_series(1, 50000) AS g;

INSERT INTO chirps (id, author_id, body, created_at)
SELECT g, 1 + ((g::bigint * 48271 + 41) % 50000), format(
    (ARRAY[
        'The morning train was unusually quiet. I got a seat by the window and finally finished the chapter I started yesterday. Field note %s.',
        'We tried a new recipe with lemon and rosemary tonight. The kitchen still smells wonderful, and there is enough left for lunch. Entry %s.',
        'The library put the seed exchange next to the front desk. I brought extra tomato seeds and went home with sunflowers. Garden journal %s.',
        'I took the longer route along the river after work. The clouds broke just as I reached the footbridge, and the water looked silver. Walk %s.',
        'A friend lent me a small film camera for the weekend. I am still guessing the exposure, but waiting for the prints is part of the fun. Roll %s.',
        'Someone repaired the loose step on the trail this week. I only noticed on the way back, when I carried my coffee without spilling it. Note %s.',
        'The bakery had rye loaves out before sunrise. I carried one home wrapped in paper and ate the first slice while it was warm. Dispatch %s.',
        'Our neighborhood book swap is growing. I left two mysteries and found a guide to identifying the birds that visit my balcony. Update %s.'
    ])[1 + (g % 8)], g),
    TIMESTAMPTZ '2026-01-01 00:00:00+00' + (g * interval '1 second')
FROM generate_series(1, 2000000) AS g;

CREATE INDEX idx_chirps_feed ON chirps (created_at DESC, id DESC);
CREATE INDEX idx_chirps_author_id ON chirps (author_id);

SELECT setval('authors_id_seq', 50000);
SELECT setval('chirps_id_seq', 2000000);
