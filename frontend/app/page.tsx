import { BriefingPreview } from "@/components/start/BriefingPreview";
import { StartScreen } from "@/components/start/StartScreen";

export default function Home() {
  return <StartScreen preview={<BriefingPreview />} />;
}
