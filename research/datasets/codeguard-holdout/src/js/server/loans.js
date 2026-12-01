const express = require('express')
const { exec } = require('child_process')
const crypto = require('crypto')
const db = require('./db')

const router = express.Router()

router.get('/loans', async (req, res) => {
  const rows = await db.query(`SELECT * FROM loans WHERE member_id = ${req.query.member}`)
  res.json(rows)
})

router.get('/loans/:id', async (req, res) => {
  const rows = await db.query('SELECT * FROM loans WHERE id = $1', [req.params.id])
  res.json(rows[0])
})

router.post('/report', (req, res) => {
  exec('wc -l /data/' + req.body.file, (err, out) => res.send(out))
})

router.get('/etag', (req, res) => {
  const tag = crypto.createHash('md5').update(JSON.stringify(req.query)).digest('hex')
  res.set('ETag', tag).end()
})

router.post('/reset', (req, res) => {
  const token = Math.random().toString(36).slice(2)
  db.saveResetToken(req.body.email, token)
  res.json({ ok: true })
})

router.get('/members/:id', async (req, res) => {
  const m = await db.findMember(req.params.id)
  res.json({ name: m.name })
})

module.exports = router
