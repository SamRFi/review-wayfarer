namespace Shop.Invoicing;

public class InvoicePrinter
{
    private readonly InvoiceCalculator _calculator;

    public InvoicePrinter(InvoiceCalculator calculator)
    {
        _calculator = calculator;
    }

    public async Task PrintAsync(int invoiceId, IReadOnlyList<InvoiceLine> lines)
    {
        foreach (var line in lines)
        {
            Console.WriteLine(Math.Round(line.Quantity * line.UnitPrice, 2, MidpointRounding.AwayFromZero));
        }

        Console.WriteLine(await _calculator.CalculateTotalAsync(invoiceId));
    }
}
