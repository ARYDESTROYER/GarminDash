import { ChatPanel } from "@/components/chat/chat-panel";
import { PageHeader } from "@/components/page-header";

export const metadata = { title: "Chat" };

export default function ChatPage() {
  return (
    <div>
      <PageHeader
        title="Chat"
        description="Local-default assistant grounded in your own records. Pick a model; cloud models require egress consent."
      />
      <ChatPanel />
    </div>
  );
}
