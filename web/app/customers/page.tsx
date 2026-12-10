import { Mail, Phone, Users } from "lucide-react";

import { Badge, Card, SectionHeading, buttonClass } from "@/components/ui";
import { formatCurrency } from "@/lib/format";

const CUSTOMERS = [
  {
    name: "Sajibur Rahman",
    email: "sajibur@mail.com",
    phone: "0812 3456 7890",
    orders: 48,
    spend: 12_650_000,
    segment: "Loyal",
  },
  {
    name: "Ani Pratiwi",
    email: "ani.pratiwi@mail.com",
    phone: "0813 7788 1122",
    orders: 41,
    spend: 10_240_000,
    segment: "Loyal",
  },
  {
    name: "Budi Santoso",
    email: "budi.s@mail.com",
    phone: "0857 2211 3344",
    orders: 36,
    spend: 8_950_000,
    segment: "Regular",
  },
  {
    name: "Citra Dewi",
    email: "citra.dewi@mail.com",
    phone: "0821 9988 7766",
    orders: 29,
    spend: 7_120_000,
    segment: "Regular",
  },
  {
    name: "Dewi Lestari",
    email: "dewi.l@mail.com",
    phone: "0819 4455 6677",
    orders: 24,
    spend: 5_480_000,
    segment: "New",
  },
];

export default function CustomersPage() {
  return (
    <div className="space-y-4">
      <section className="flex flex-wrap items-end justify-between gap-3 px-1 pt-1">
        <div>
          <h1 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[34px]">
            Customers
          </h1>
          <p className="mt-1 text-[12.5px] text-muted">
            Customer segmentation by purchase frequency and spend.
          </p>
        </div>
        <Badge tone="accent" className="px-3 py-1.5">
          <Users className="h-3.5 w-3.5" />
          1,208 customers
        </Badge>
      </section>

      <Card>
        <SectionHeading
          title="Customer List"
          subtitle="Sorted by total spend."
          action={
            <button type="button" className={buttonClass({ variant: "outline", size: "sm" })}>
              Export
            </button>
          }
        />
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[720px] text-left text-[12px]">
            <thead>
              <tr className="border-b border-line text-[10px] uppercase tracking-wide text-muted">
                <th className="py-2.5 font-medium">Customer</th>
                <th className="py-2.5 font-medium">Contact</th>
                <th className="py-2.5 font-medium">Orders</th>
                <th className="py-2.5 font-medium">Total Spend</th>
                <th className="py-2.5 font-medium">Segment</th>
              </tr>
            </thead>
            <tbody>
              {CUSTOMERS.map((customer, index) => (
                <tr key={customer.email} className="border-b border-line/60">
                  <td className="py-3">
                    <span className="inline-flex items-center gap-2.5">
                      <span className="grid h-8 w-8 place-items-center rounded-full bg-black/[0.05] text-[10px] font-semibold">
                        {String(index + 1).padStart(2, "0")}
                      </span>
                      <span className="font-medium">{customer.name}</span>
                    </span>
                  </td>
                  <td className="py-3 text-ink/60">
                    <span className="flex flex-col gap-0.5 text-[10.5px]">
                      <span className="inline-flex items-center gap-1.5">
                        <Mail className="h-3 w-3" /> {customer.email}
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <Phone className="h-3 w-3" /> {customer.phone}
                      </span>
                    </span>
                  </td>
                  <td className="py-3">{customer.orders}</td>
                  <td className="py-3 font-medium">
                    {formatCurrency(customer.spend)}
                  </td>
                  <td className="py-3">
                    <Badge
                      tone={customer.segment === "Loyal" ? "success" : "neutral"}
                    >
                      {customer.segment}
                    </Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
