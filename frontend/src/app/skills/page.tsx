import { redirect } from "next/navigation";

export default function SkillsPage() {

  redirect("/?chatHistoryOpen=true&view=skills");

}