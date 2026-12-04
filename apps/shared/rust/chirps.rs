use serde::Serialize;

#[derive(Serialize)]
pub struct Author {
    pub id: i64,
    pub name: String,
    pub handle: String,
}

#[derive(Serialize)]
pub struct Item {
    pub id: i64,
    pub body: String,
    pub created_at: String,
    pub author: Author,
}

#[derive(Serialize)]
pub struct Page {
    data: Vec<Item>,
    next_cursor: Option<i64>,
}

pub fn page(mut data: Vec<Item>, limit: usize) -> Page {
    let next_cursor = if data.len() > limit {
        data.truncate(limit);
        data.last().map(|item| item.id)
    } else {
        None
    };
    Page { data, next_cursor }
}

pub fn id(value: &str) -> Option<i64> {
    if !value.bytes().all(|byte| byte.is_ascii_digit()) {
        return None;
    }
    value.parse().ok().filter(|id| *id > 0)
}

pub fn limit(value: &str) -> usize {
    let digits = value.strip_prefix('-').unwrap_or(value);
    if digits.is_empty() || !digits.bytes().all(|byte| byte.is_ascii_digit()) {
        return 20;
    }
    if value.starts_with('-') {
        return 1;
    }
    digits
        .trim_start_matches('0')
        .parse::<usize>()
        .unwrap_or_else(|_| {
            if digits.bytes().all(|byte| byte == b'0') {
                0
            } else {
                usize::MAX
            }
        })
        .clamp(1, 50)
}

pub fn valid_body(value: &str) -> bool {
    !value.is_empty() && value.chars().count() <= 280 && !value.contains('\0')
}
