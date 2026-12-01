const express = require("express");
const orders = require("./routes/orders");
const { renderNotice } = require("./lib/view");

const app = express();
app.use(express.json());

app.get("/orders", orders.list);
app.post("/orders/export", orders.exportOrders);

app.get("/notice", (req, res) => {
  res.send(renderNotice(req.query.msg));
});

app.get("/go", (req, res) => {
  res.redirect(req.query.next);
});

app.listen(3000);
