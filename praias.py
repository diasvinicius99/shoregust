"""Praias de Florianópolis e classificação pela origem do vento."""

# Azimute (graus) para onde cada praia abre. Pântano do Sul é aproximado.
PRAIAS = {
    "Daniela": 328, "Jurerê": 4, "Canasvieiras": 340, "Cachoeira": 311,
    "Ponta das Canas": 250, "Lagoinha do Norte": 335, "Brava": 80,
    "Ingleses": 44, "Santinho": 117, "Moçambique": 120, "Barra da Lagoa": 45,
    "Mole": 120, "Joaquina": 136, "Campeche": 107, "Armação": 62,
    "Matadeiro": 37, "Pântano do Sul": 180, "Açores": 140, "Solidão": 125,
}
SETORES = ["norte", "nordeste", "leste", "sudeste", "sul", "sudoeste", "oeste", "noroeste"]


def diferenca(praia, vento):
    """Ângulo (0 a 180) entre a abertura da praia e a origem do vento."""
    d = abs(PRAIAS[praia] - vento) % 360
    return min(d, 360 - d)


def classe(praia, vento):
    d = diferenca(praia, vento)
    return "abrigada" if d >= 120 else "exposta" if d <= 60 else "lateral"


def setor(vento):
    """Índice de 0 (norte) a 7 (noroeste)."""
    return int((vento + 22.5) // 45) % 8


def ranking(vento, abrigadas=4, expostas=3):
    """Listas de (praia, classe): as mais abrigadas e as mais expostas."""
    ordem = sorted(PRAIAS, key=lambda p: -diferenca(p, vento))
    par = lambda p: (p, classe(p, vento))
    return [par(p) for p in ordem[:abrigadas]], [par(p) for p in ordem[::-1][:expostas]]
