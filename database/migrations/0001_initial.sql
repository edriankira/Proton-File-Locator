-- Initial schema for Proton File Locator.

CREATE TABLE proton_prefixes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    proton_id       TEXT NOT NULL,
    prefix_path     TEXT NOT NULL UNIQUE,
    library_path    TEXT,
    game_name       TEXT,
    name_source     TEXT,              -- 'user', 'steam', 'shortcut' or NULL
    first_seen      REAL NOT NULL,
    last_scanned    REAL,
    last_modified   REAL,
    file_count      INTEGER NOT NULL DEFAULT 0,
    monitored       INTEGER NOT NULL DEFAULT 0,
    present         INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE scanned_files (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    prefix_id       INTEGER NOT NULL REFERENCES proton_prefixes(id) ON DELETE CASCADE,
    file_path       TEXT NOT NULL,
    relative_path   TEXT NOT NULL,
    is_dir          INTEGER NOT NULL DEFAULT 0,
    file_size       INTEGER NOT NULL DEFAULT 0,
    modified_time   REAL NOT NULL DEFAULT 0,
    inode           INTEGER,
    file_hash       TEXT,
    file_type       TEXT,
    first_seen      REAL NOT NULL,
    last_seen       REAL NOT NULL,
    status          TEXT NOT NULL DEFAULT 'present',   -- 'present' | 'deleted'
    UNIQUE (prefix_id, relative_path)
);
CREATE INDEX idx_scanned_files_prefix_status ON scanned_files(prefix_id, status);

CREATE TABLE save_locations (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    prefix_id       INTEGER NOT NULL REFERENCES proton_prefixes(id) ON DELETE CASCADE,
    folder_path     TEXT NOT NULL UNIQUE,
    label           TEXT,
    category        TEXT NOT NULL,     -- 'save' | 'config' | 'profile' | 'other'
    user_confirmed  INTEGER NOT NULL DEFAULT 1,
    created_at      REAL NOT NULL
);

CREATE TABLE symlinks (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    save_location_id    INTEGER REFERENCES save_locations(id) ON DELETE SET NULL,
    source_path         TEXT NOT NULL,
    destination_path    TEXT NOT NULL,
    status              TEXT NOT NULL,  -- 'ok' | 'broken' | 'missing' | 'changed' | 'not_a_link' | 'removed'
    created_at          REAL NOT NULL,
    last_validated      REAL
);

CREATE TABLE backups (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    save_location_id    INTEGER REFERENCES save_locations(id) ON DELETE SET NULL,
    source_path         TEXT NOT NULL,
    backup_path         TEXT NOT NULL UNIQUE,
    backup_date         REAL NOT NULL,
    backup_size         INTEGER NOT NULL DEFAULT 0,
    file_count          INTEGER NOT NULL DEFAULT 0,
    kind                TEXT NOT NULL DEFAULT 'manual',  -- 'manual' | 'pre_restore'
    status              TEXT NOT NULL,  -- 'ok' | 'unstable' | 'invalid' | 'missing' | 'deleted'
    note                TEXT
);

CREATE TABLE scan_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    prefix_id       INTEGER NOT NULL REFERENCES proton_prefixes(id) ON DELETE CASCADE,
    scan_date       REAL NOT NULL,
    trigger         TEXT NOT NULL DEFAULT 'manual',
    is_baseline     INTEGER NOT NULL DEFAULT 0,
    total_files     INTEGER NOT NULL DEFAULT 0,
    new_files       INTEGER NOT NULL DEFAULT 0,
    new_dirs        INTEGER NOT NULL DEFAULT 0,
    modified_files  INTEGER NOT NULL DEFAULT 0,
    deleted_files   INTEGER NOT NULL DEFAULT 0,
    renamed_files   INTEGER NOT NULL DEFAULT 0,
    duration        REAL NOT NULL DEFAULT 0
);

CREATE TABLE scan_changes (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id             INTEGER NOT NULL REFERENCES scan_history(id) ON DELETE CASCADE,
    prefix_id           INTEGER NOT NULL REFERENCES proton_prefixes(id) ON DELETE CASCADE,
    change_type         TEXT NOT NULL,  -- 'new_file' | 'new_dir' | 'modified' | 'deleted' | 'deleted_dir' | 'renamed'
    relative_path       TEXT NOT NULL,
    old_relative_path   TEXT,
    is_dir              INTEGER NOT NULL DEFAULT 0,
    file_size           INTEGER,
    category            TEXT
);
CREATE INDEX idx_scan_changes_scan ON scan_changes(scan_id);

CREATE TABLE settings (
    key     TEXT PRIMARY KEY,
    value   TEXT NOT NULL
);
