from app.analysis import context
from app.analysis.context_clike import blank

JS = {
    "src/server.js": """const express = require("express");
const { findUser } = require("./db/users");
const app = express();

// findUser("comment") 는 호출이 아니다
app.get("/users", async (req, res) => {
  const rows = await findUser(req.query.name);
  res.json(rows);
});

app.post("/admin/run", authorize, runJob);

function runJob(req, res) {
  helper(req.body.cmd);
}

const helper = (cmd) => {
  require("child_process").exec(cmd);
};
""",
    "src/db/users.ts": """import { pool } from "./pool";

export async function findUser(name: string) {
  const sql = `SELECT * FROM users WHERE name = '${name}'`;
  return pool.query(sql);
}

export class Repo {
  async remove(id: number): Promise<void> {
    await pool.query("DELETE FROM t WHERE id = " + id);
  }
}
""",
    "src/db/pool.ts": "export const pool = { query: (s: string) => s };\n",
    "app/api/items/route.ts": "export async function GET(req: Request) {\n  return Response.json([]);\n}\n",
}

JAVA = {
    "src/main/java/demo/UserController.java": """package demo;

@RestController
public class UserController {
    private final UserDao dao = new UserDao();

    @GetMapping("/users")
    public List<User> list(@RequestParam String name) {
        return dao.find(name);
    }

    private void unused() {}
}
""",
    "src/main/java/demo/UserDao.java": """package demo;

public class UserDao {
    public List<User> find(String name) throws SQLException {
        String q = "SELECT * FROM users WHERE name = '" + name + "'";
        return run(q);
    }

    private List<User> run(String q) {
        if (q.isEmpty()) { return null; }
        return null;
    }
}
""",
}


def test_blank_keeps_positions():
    src = 'a("x(y)"); // b(1)\n/* c(2) */ d(`e${f(3)}`)\n'
    out = blank(src, "javascript")
    assert len(out) == len(src) and out.count("\n") == 2
    assert "y" not in out and "b(1)" not in out and "c(2)" not in out and "f(3)" not in out
    assert "a(" in out and "d(" in out


def test_js_functions_routes_and_callers():
    idx = context.build_index(JS)
    names = {(f.path, f.qualname) for f in idx.funcs}
    assert ("src/db/users.ts", "findUser") in names and ("src/db/users.ts", "remove") in names
    assert ("src/server.js", "helper") in names and ("src/server.js", "runJob") in names
    assert idx.links["src/server.js"] == {"src/db/users.ts"}  # require 의 확장자 없는 경로 해석
    # findUser 는 Express 라우트 핸들러 안에서 호출된다 → 진입점
    ctx = context.caller_context(idx, "src/db/users.ts", 4)
    assert "`findUser` 함수" in ctx and "src/server.js:7" in ctx and "웹 요청 진입점" in ctx
    assert "comment" not in ctx.split("호출부")[1].split("\n")[0]
    # helper ← runJob(이름으로 등록된 라우트 핸들러) 2단계
    ctx = context.caller_context(idx, "src/server.js", 19)
    assert "`runJob`" in ctx and "진입점" in ctx


def test_nextjs_route_handler_is_entrypoint():
    idx = context.build_index(JS)
    f = idx.enclosing("app/api/items/route.ts", 2)
    assert f.name == "GET" and f.is_entrypoint


def test_java_methods_annotations_and_callers():
    idx = context.build_index(JAVA)
    f = idx.enclosing("src/main/java/demo/UserDao.java", 5)
    assert f.qualname == "UserDao.find" and (f.start, f.end) == (4, 7)
    assert idx.enclosing("src/main/java/demo/UserController.java", 9).is_entrypoint
    ctx = context.caller_context(idx, "src/main/java/demo/UserDao.java", 5)
    assert "UserController.java:9" in ctx and "웹 요청 진입점" in ctx and "GetMapping" in ctx
    assert idx.importers_of("src/main/java/demo/UserDao.java") == ["src/main/java/demo/UserController.java"]


def test_python_index_unchanged_and_testgen_frameworks():
    from app.analysis import testgen

    files = {**JS, "app/calc.py": "def add(a, b):\n    return a + b\n"}
    idx = context.build_index(files)
    targets = testgen.select_targets(idx, {}, 50)
    assert [t.func.name for t in targets if t.framework == "pytest"] == ["add"]
    assert all(t.framework == "jest" and t.path.endswith((".js", ".ts")) for t in targets if t.framework != "pytest")  # Java 는 대상 아님
