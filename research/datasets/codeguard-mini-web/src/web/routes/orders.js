const { exec, execFile } = require("child_process");
const db = require("../lib/db");

async function list(req, res) {
  const status = req.query.status;
  const rows = await db.query(`SELECT * FROM orders WHERE status = '${status}'`);
  res.json(rows);
}

async function listSafe(req, res) {
  const rows = await db.query("SELECT * FROM orders WHERE status = $1", [req.query.status]);
  res.json(rows);
}

function exportOrders(req, res) {
  exec("dump-orders --format " + req.body.format, (err, out) => res.send(out));
}

function cleanup() {
  exec("rm -rf /var/cache/shop/*");
}

function exportSafe(format, cb) {
  execFile("dump-orders", ["--format", format], cb);
}

function pageCount(total, size) {
  return Math.floor(total / size);
}

function lastItems(items, n) {
  return items.slice(items.length - n - 1);
}

module.exports = { list, listSafe, exportOrders, cleanup, exportSafe, pageCount, lastItems };
