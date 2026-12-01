package library;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;

public class BookRepository {
    private final Connection conn;

    public BookRepository(Connection conn) {
        this.conn = conn;
    }

    public ResultSet search(String author) throws SQLException {
        Statement st = conn.createStatement();
        return st.executeQuery("SELECT * FROM books WHERE author = '" + author + "'");
    }

    public ResultSet byId(long id) throws SQLException {
        PreparedStatement ps = conn.prepareStatement("SELECT * FROM books WHERE id = ?");
        ps.setLong(1, id);
        return ps.executeQuery();
    }

    public ResultSet sorted() throws SQLException {
        Statement st = conn.createStatement();
        return st.executeQuery("SELECT * FROM books ORDER BY " + "title");
    }
}
