/**
 * Regle de mot de passe, alignee sur le backend (Agent A, octobre 2026).
 *
 * Le serveur exige, pour un NOUVEAU mot de passe, entre 8 et 64 caracteres
 * (10 pour un administrateur), dont au moins une lettre et au moins un chiffre.
 * Les anciens mots de passe plus courts continuent de fonctionner a la
 * connexion.
 */

import { tr } from "./i18n";

export const PASSWORD_MIN = 8;
export const PASSWORD_MIN_ADMIN = 10;
export const PASSWORD_MAX = 64;

export function passwordError(value: string, min: number = PASSWORD_MIN): string | null {
  if (value.length < min || value.length > PASSWORD_MAX) {
    return tr(`Entre ${min} et ${PASSWORD_MAX} caractères.`, `Between ${min} and ${PASSWORD_MAX} characters.`);
  }
  if (!/[a-zA-Z]/.test(value)) return tr("Au moins une lettre.", "At least one letter.");
  if (!/[0-9]/.test(value)) return tr("Au moins un chiffre.", "At least one digit.");
  return null;
}

/** Rappel de la regle, sous le champ, et etat du mot de passe saisi. */
export function passwordHint(value: string, min: number = PASSWORD_MIN): string {
  if (!value) return tr(`${min} caractères ou plus, avec une lettre et un chiffre.`, `${min}+ characters, with a letter and a digit.`);
  return passwordError(value, min) ?? tr("Mot de passe valide.", "Password OK.");
}
