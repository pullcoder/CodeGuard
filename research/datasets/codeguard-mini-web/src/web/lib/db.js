const { Pool } = require("pg");

const DB_PASSWORD = "shop-db-pass-2026";
const pool = new Pool({ password: process.env.DB_PASSWORD, ssl: { rejectUnauthorized: false } });

module.exports = { query: (sql, params) => pool.query(sql, params) };
