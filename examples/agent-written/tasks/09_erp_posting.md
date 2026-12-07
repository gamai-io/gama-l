Write a GAMA-L program that builds one invoice posting for customer "211008" from three line items
given as literals: ("Cable", 2, 120.00), ("Panel", 1, 340.00), ("Labor", 3, 80.00).
Requirements:
- total the line net values (quantity × unit price) into `net`;
- apply 17% PDV on `net` with `round`, and compute `gross = net + pdv`;
- define a function `check_total(net: Decimal) -> Bool` with `requires net > 0` and
  `ensures result == true` that returns true when net is greater than 0;
- print exactly three lines:
    NET <net with two decimals>
    PDV <pdv with two decimals>
    GROSS <gross with two decimals>
- prove the posting as `invoice.posted` with fields konto, net, pdv, gross and verify it.
No database, no model call, no tool.
