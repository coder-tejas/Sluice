"use client";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { SidebarContent } from "@/components/layout/sidebar";
import { useUiStore } from "@/lib/store";
export function MobileNav() {
  const open = useUiStore((state) => state.mobileNavOpen);
  const setOpen = useUiStore((state) => state.setMobileNavOpen);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="left-0 top-0 h-full w-[280px] max-w-[85vw] translate-x-0 translate-y-0 rounded-none border-y-0 border-l-0 p-0 data-[state=open]:slide-in-from-left">
        <DialogTitle className="sr-only">Navigation</DialogTitle>
        <SidebarContent onNavigate={() => setOpen(false)} />
      </DialogContent>
    </Dialog>
  );
}
