Write a GAMA-L program that reads `select konto, neto from kupdob` with `sql`, filters konto equal to
"211008", sums `neto`, rounds it to 2 decimals, and prints it. The program is only type-checked, the
database is not present, so declare the effect `sql.read` correctly.
