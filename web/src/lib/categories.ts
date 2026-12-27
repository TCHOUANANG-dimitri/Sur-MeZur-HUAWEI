// Libellés AFFICHÉS des catégories : les noms viennent des dossiers importés, sans accents.
// La donnée (et ce qui en dérive : filtres, adresses) garde le nom d'origine.
const LIBELLES: Record<string, string> = {
  "robe de soiree": "Robe de soirée",
  "vetement traditionnel": "Vêtement traditionnel",
};

export function libelleCategorie(nom: string): string;
export function libelleCategorie(nom: string | null | undefined): string | null | undefined;
export function libelleCategorie(nom: string | null | undefined) {
  return nom ? LIBELLES[nom.toLowerCase()] ?? nom : nom;
}
