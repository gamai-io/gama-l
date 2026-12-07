Write a GAMA-L program with a function `discount(price: Decimal, pct: Decimal) -> Decimal` that has
`requires pct > 0` and `ensures result < price`, returns the price reduced by `pct` percent, and
prints the result for price 200.00 and pct 15. The single printed line must be exactly: 170.00
