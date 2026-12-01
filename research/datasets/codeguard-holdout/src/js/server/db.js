const { Pool } = require('pg')

const pool = new Pool({ connectionString: process.env.DATABASE_URL })

async function query(sql, params) {
  const r = await pool.query(sql, params)
  return r.rows
}

async function findMember(id) {
  const rows = await query('SELECT * FROM members WHERE id = $1', [id])
  return rows[0]
}

async function saveResetToken(email, token) {
  await query('UPDATE members SET reset_token = $1 WHERE email = $2', [token, email])
}

module.exports = { query, findMember, saveResetToken }
