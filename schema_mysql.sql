CREATE TABLE IF NOT EXISTS users (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(80) NOT NULL,
    email VARCHAR(254) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS budgets (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    month CHAR(7) NOT NULL,
    amount BIGINT NOT NULL,
    UNIQUE(user_id,month),
    FOREIGN KEY(user_id) REFERENCES users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS statements (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    filename VARCHAR(160) NOT NULL,
    fingerprint CHAR(64) NOT NULL,
    rows_json LONGTEXT NOT NULL,
    total BIGINT NOT NULL,
    status VARCHAR(10) NOT NULL DEFAULT 'draft',
    counts_budget BOOLEAN NOT NULL DEFAULT 0,
    UNIQUE(user_id,fingerprint),
    FOREIGN KEY(user_id) REFERENCES users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS transactions (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    amount BIGINT NOT NULL,
    type VARCHAR(10) NOT NULL,
    category VARCHAR(40) NOT NULL,
    description VARCHAR(160) NOT NULL DEFAULT '',
    date DATE NOT NULL,
    source VARCHAR(10) NOT NULL DEFAULT 'manual',
    counts_budget BOOLEAN NOT NULL DEFAULT 1,
    statement_id BIGINT,
    INDEX(user_id,date),
    FOREIGN KEY(user_id) REFERENCES users(id),
    FOREIGN KEY(statement_id) REFERENCES statements(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS savings (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    amount BIGINT NOT NULL,
    note VARCHAR(160) NOT NULL DEFAULT '',
    date DATE NOT NULL,
    auto_month CHAR(7),
    UNIQUE(user_id,auto_month),
    FOREIGN KEY(user_id) REFERENCES users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS shortcuts (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    name VARCHAR(40) NOT NULL,
    amount BIGINT NOT NULL,
    category VARCHAR(40) NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
