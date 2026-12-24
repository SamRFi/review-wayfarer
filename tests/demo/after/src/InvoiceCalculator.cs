namespace Shop.Invoicing;

public class InvoiceCalculator
{
    private const int Decimals = 2;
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
            var amount = RoundLine(line);
            total += amount;
        }

        return total;
    }

    // The printed invoice rounds the same way, so the total equals the sum of what the customer sees.
    private static decimal RoundLine(InvoiceLine line)
    {
        return Math.Round(line.Quantity * line.UnitPrice, Decimals, MidpointRounding.AwayFromZero);
    }
}
