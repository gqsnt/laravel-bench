use laravel::model::{BelongsTo, model};
use laravel::time::Timestamp;

#[model]
pub struct Author {
    pub id: i64,
    pub name: String,
    pub handle: String,
    #[default]
    pub created_at: Timestamp,
}

#[model]
pub struct Chirp {
    pub id: i64,
    pub author_id: i64,
    pub body: String,
    #[default]
    pub created_at: Timestamp,
    #[belongs_to]
    pub author: BelongsTo<Author>,
}
