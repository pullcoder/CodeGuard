package shop;

import java.util.List;

@RestController
public class OrderController {
    private final OrderDao dao = new OrderDao();

    @GetMapping("/orders")
    public List<Order> list(@RequestParam String status) {
        return dao.findByStatus(status);
    }

    @GetMapping("/orders/count")
    public int pages(@RequestParam int total, @RequestParam int size) {
        return total / size;
    }

    @PostMapping("/admin/orders/delete")
    public void delete(@RequestParam long id) {
        dao.delete(id);
    }
}
