import { EmptyState, TextLink } from "@/components/ui";

export default function PoliticianNotFound() {
  return (
    <EmptyState title="找不到這位政治人物">
      連結可能已失效。<TextLink href="/">回到首頁</TextLink>
    </EmptyState>
  );
}
