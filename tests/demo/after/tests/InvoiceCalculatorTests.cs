namespace Shop.Invoicing.Tests;

public class InvoiceCalculatorTests
{
    [Test]
    public async Task TotalIsTheSumOfThePrintedLines()
    {
        var store = new FakeInvoiceStore(new InvoiceLine(3, 0.335m), new InvoiceLine(3, 0.335m));

        var total = await new InvoiceCalculator(store).CalculateTotalAsync(invoiceId: 1);

        Assert.That(total, Is.EqualTo(2.02m));
    }
}
