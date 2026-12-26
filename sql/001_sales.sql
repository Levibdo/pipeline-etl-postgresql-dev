-- Uma linha por item de venda. A chave identifica o item globalmente.
-- A transformação deve rejeitar mais de duas casas antes da conversão SQL.
CREATE TABLE public.sales (
    sale_id TEXT PRIMARY KEY,
    sale_date DATE NOT NULL,
    product_code TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price NUMERIC(12, 2) NOT NULL,

    CONSTRAINT sales_id_normalized CHECK (
        sale_id <> '' AND sale_id = btrim(sale_id, E' \t')
    ),
    CONSTRAINT sales_date_range CHECK (
        sale_date BETWEEN DATE '0001-01-01' AND DATE '9999-12-31'
    ),
    CONSTRAINT sales_product_normalized CHECK (
        product_code <> '' AND product_code = btrim(product_code, E' \t')
    ),
    CONSTRAINT sales_quantity_positive CHECK (quantity > 0),
    -- O limite superior também exclui NaN, que o PostgreSQL ordena acima dos números.
    CONSTRAINT sales_price_range CHECK (unit_price BETWEEN 0 AND 9999999999.99)
);
