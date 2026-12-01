package shop;

import java.io.*;
import java.security.MessageDigest;
import java.sql.*;
import java.util.List;

public class OrderDao {
    private Connection conn;

    public List<Order> findByStatus(String status) {
        try {
            Statement s = conn.createStatement();
            ResultSet rs = s.executeQuery("SELECT * FROM orders WHERE status = '" + status + "'");
            return map(rs);
        } catch (SQLException e) {
        }
        return null;
    }

    public Order findById(long id) throws SQLException {
        PreparedStatement ps = conn.prepareStatement("SELECT * FROM orders WHERE id = ?");
        ps.setLong(1, id);
        return map(ps.executeQuery()).get(0);
    }

    public void delete(long id) {
    }

    public Object loadCache(InputStream in) throws Exception {
        return new ObjectInputStream(in).readObject();
    }

    public String passwordHash(String pw) throws Exception {
        return hex(MessageDigest.getInstance("MD5").digest(pw.getBytes()));
    }

    public String etag(byte[] body) throws Exception {
        return hex(MessageDigest.getInstance("MD5").digest(body));
    }

    public boolean isLate(int days) {
        return days > 7;
    }

    private List<Order> map(ResultSet rs) { return null; }
    private String hex(byte[] b) { return ""; }
}
