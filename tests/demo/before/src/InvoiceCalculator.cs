namespace Shop.Invoicing;

public class InvoiceCalculator
{
    private readonly IInvoiceStore _store;

    public InvoiceCalculator(IInvoiceStore store)
    {
        _store = store;
    }

    public async Task<decimal> CalculateTotalAsync(int invoiceId)
    {
        var lines = await _store.ReadLinesAsync(invoiceId);
        var total = 0m;

        foreach (var line in lines)
        {
            total += line.Quantity * line.UnitPrice;
        }

        return Math.Round(total, 2);
    }
}
