"""
Storage and Metadata Manager for CryptoPilot AI.
Supports CSV, Parquet (when pyarrow/fastparquet is available), and SQLite metadata tracking.
"""

import os
import sqlite3
import pandas as pd
from typing import Optional, Dict, Any, List

DEFAULT_DB_PATH = os.path.join("data", "metadata", "catalog.db")


def init_catalog_db(db_path: str = DEFAULT_DB_PATH) -> None:
    """Initializes SQLite tables for tracking historical datasets and runs."""
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS datasets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        market TEXT NOT NULL,          -- 'crypto' or 'indian_market'
        symbol TEXT NOT NULL,
        interval TEXT NOT NULL,        -- '1m', '5m', '15m', '1h', '4h', '1d'
        period TEXT NOT NULL,          -- e.g. '2023-12' or '2023'
        file_path TEXT NOT NULL UNIQUE,
        rows INTEGER NOT NULL,
        start_time TEXT NOT NULL,
        end_time TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS data_quality_audits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        dataset_id INTEGER,
        missing_count INTEGER,
        duplicates_count INTEGER,
        zero_price_count INTEGER,
        time_gaps_count INTEGER,
        status TEXT NOT NULL,
        audit_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(dataset_id) REFERENCES datasets(id)
    )
    """)
    
    conn.commit()
    conn.close()


def register_dataset(
    market: str,
    symbol: str,
    interval: str,
    period: str,
    file_path: str,
    rows: int,
    start_time: str,
    end_time: str,
    sha256: str,
    db_path: str = DEFAULT_DB_PATH
) -> int:
    """Registers or updates a dataset in the SQLite catalog."""
    init_catalog_db(db_path)
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    cursor.execute("""
    INSERT INTO datasets (market, symbol, interval, period, file_path, rows, start_time, end_time, sha256)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(file_path) DO UPDATE SET
        rows=excluded.rows,
        start_time=excluded.start_time,
        end_time=excluded.end_time,
        sha256=excluded.sha256
    """, (market, symbol, interval, period, file_path, rows, str(start_time), str(end_time), sha256))
    
    dataset_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return dataset_id


def list_datasets(db_path: str = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    """Lists all registered datasets."""
    init_catalog_db(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM datasets ORDER BY id DESC")
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return rows
