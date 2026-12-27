import type { GarmentModel } from "@/lib/api/types";
import type { Card } from "./types";

/** Carte du contrat -> fiche de catalogue : la fiche s'ouvre avec ce qu'on sait deja. */
export function cardToModel(c: Card): GarmentModel {
  return {
    id: c.id,
    category: c.category,
    name: c.name,
    name_en: c.name_en,
    description: c.description ?? null,
    description_en: c.description_en,
    base_price: null,
    style_tags: [],
    thumbnail_color: c.image?.color ?? "#7C3AED",
    photo_url: c.image?.url ?? null,
    photos: c.image?.url ? [c.image.url] : [],
    like_count: c.like_count,
    liked_by_me: c.liked_by_me,
  };
}
