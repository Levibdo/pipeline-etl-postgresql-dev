-- Conferência somente para leitura. Em ambas as execuções da amostra,
-- partindo da tabela vazia, são esperadas 5 vendas, 11 unidades e 55.29.
SELECT count(*) AS sales_count,
       coalesce(sum(quantity), 0) AS units,
       coalesce(sum(quantity * unit_price), 0.00) AS total
FROM public.sales;

SELECT sale_id, sale_date, product_code, quantity, unit_price
FROM public.sales
ORDER BY sale_id;
