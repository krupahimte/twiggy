import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Gallery } from "./Gallery";

export const metadata: Metadata = { title: "Components", robots: { index: false } };

/** Every component in every state, for tests and for looking at. Never part of a deployment. */
export default function GalleryPage() {
  if (process.env.COMPONENT_GALLERY !== "1") notFound();
  return <Gallery />;
}
