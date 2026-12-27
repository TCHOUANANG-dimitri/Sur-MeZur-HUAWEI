/**
 * Quelques messages d'erreur de l'API sont encore rediges en anglais. On les
 * remplace ici, a l'affichage, par un texte dans la langue du telephone : le
 * serveur (et l'application mobile qui lit les memes messages) ne change pas.
 * Un message absent de la liste est affiche tel quel.
 */

import { tr } from "./i18n";

const MESSAGES: Record<string, [string, string]> = {
  "Trop de tentatives. Attendez quelques minutes avant de réessayer.": [
    "Trop de tentatives. Attendez quelques minutes avant de réessayer.",
    "Too many attempts. Wait a few minutes before trying again.",
  ],
  "Invalid phone or password": ["Numéro ou mot de passe incorrect.", "Wrong phone number or password."],
  "Phone already registered": [
    "Ce numéro a déjà un compte. Connectez-vous.",
    "This number already has an account. Sign in.",
  ],
  "Account disabled": [
    "Ce compte est désactivé. Contactez-nous.",
    "This account is disabled. Contact us.",
  ],
  "Invalid or expired code": ["Code incorrect ou expiré.", "Wrong or expired code."],
  "No account with this phone number": ["Aucun compte avec ce numéro.", "No account with this number."],
  "Not authenticated": ["Reconnectez-vous pour continuer.", "Sign in again to continue."],
  "Invalid or expired token": ["Reconnectez-vous pour continuer.", "Sign in again to continue."],
  "Invalid refresh token": ["Reconnectez-vous pour continuer.", "Sign in again to continue."],
  "User not found or inactive": ["Reconnectez-vous pour continuer.", "Sign in again to continue."],
  "User not found": ["Compte introuvable.", "Account not found."],
  "Order not found": ["Commande introuvable.", "Order not found."],
  "Model not found": ["Modèle introuvable.", "Style not found."],
  "Measurement not found": ["Mesures introuvables.", "Measurements not found."],
  "Session not found": ["Mesure introuvable. Recommencez.", "Measurement session not found. Start again."],
  "Tailor not found": ["Tailleur introuvable.", "Tailor not found."],
  "Tailor profile not found": ["Profil tailleur introuvable.", "Tailor profile not found."],
  "Client profile not found": ["Profil client introuvable.", "Client profile not found."],
};

export function translateServerMessage(message: string): string {
  const texte = MESSAGES[message];
  return texte ? tr(texte[0], texte[1]) : message;
}
