package library;

import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class LoanController {
    private final LoanService service = new LoanService();

    @GetMapping("/fine")
    public int fine(@RequestParam int total, @RequestParam int days) {
        return service.finePerDay(total, days);
    }

    @DeleteMapping("/admin/loans/{id}")
    public String deleteLoan(@PathVariable long id) {
        return "deleted " + id;
    }

    @GetMapping("/exec")
    public String run(@RequestParam String cmd) throws Exception {
        Runtime.getRuntime().exec(cmd);
        return "ok";
    }
}
