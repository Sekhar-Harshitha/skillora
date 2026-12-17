import { useCallback, useEffect, useState } from "react";
import { AdminView } from "./components/AdminView";
import { AssociateView } from "./components/AssociateView";
import { BiometricModal } from "./components/BiometricModal";
import { EncryptionProofDrawer } from "./components/EncryptionProofDrawer";
import { Navbar } from "./components/Navbar";
import { SmartLmsDrawer } from "./components/SmartLmsDrawer";
import { TrainerView } from "./components/TrainerView";
import { apiV1 } from "./lib/api";
import type { AccountOut, AssociateOut, SmartLmsFeedItem, UserRole } from "./types";

export function App() {
  const [role, setRole] = useState<UserRole>("associate");
  const [account, setAccount] = useState<AccountOut | null>(null);
  const [associates, setAssociates] = useState<AssociateOut[]>([]);
  const [activeAssociate, setActiveAssociate] = useState<AssociateOut | null>(null);
  const [biometricVerified, setBiometricVerified] = useState<boolean>(false);

  const [biometricOpen, setBiometricOpen] = useState<boolean>(false);
  const [lmsOpen, setLmsOpen] = useState<boolean>(false);
  const [encryptionOpen, setEncryptionOpen] = useState<boolean>(false);

  const [lmsEvents, setLmsEvents] = useState<SmartLmsFeedItem[]>([]);
  const [seenEventCount, setSeenEventCount] = useState<number>(0);

  const loadLmsFeed = useCallback(() => {
    apiV1
      .getSmartLmsFeed(role)
      .then((items) => setLmsEvents(items))
      .catch(() => {});
  }, [role]);

  useEffect(() => {
    apiV1
      .getAccounts(role)
      .then((list) => {
        if (list.length > 0) setAccount(list[0]);
      })
      .catch(() => {});

    apiV1
      .getAssociates(role)
      .then((list) => {
        setAssociates(list);
        const preferred =
          list.find((a) => a.employee_code === "EMP-4082") || list[0] || null;
        setActiveAssociate((prev) => prev || preferred);
      })
      .catch(() => {});

    loadLmsFeed();
  }, [role, loadLmsFeed]);

  const unreadCount = Math.max(0, lmsEvents.length - seenEventCount);

  return (
    <div className="min-h-screen bg-[#FAF9F6] text-[#1E293B]">
      <Navbar
        role={role}
        onRoleChange={setRole}
        biometricVerified={biometricVerified}
        activeAssociate={activeAssociate}
        onOpenBiometricModal={() => setBiometricOpen(true)}
        onOpenLmsDrawer={() => {
          loadLmsFeed();
          setSeenEventCount(lmsEvents.length);
          setLmsOpen(true);
        }}
        onOpenEncryptionDrawer={() => setEncryptionOpen(true)}
        unreadLmsCount={unreadCount}
      />

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        <div className={role === "associate" ? "block" : "hidden"}>
          <AssociateView
            key={activeAssociate?.id ?? "default"}
            role="associate"
            isActive={role === "associate"}
            account={account}
            activeAssociate={activeAssociate}
            onWebhookActivity={loadLmsFeed}
            onOpenEncryptionProof={() => setEncryptionOpen(true)}
          />
        </div>

        {role === "trainer" && (
          <TrainerView role={role} onWebhookActivity={loadLmsFeed} />
        )}

        {role === "admin" && <AdminView role={role} />}
      </main>

      <BiometricModal
        isOpen={biometricOpen}
        role={role}
        associates={associates}
        activeAssociate={activeAssociate}
        onSelectAssociate={(assoc) => {
          setActiveAssociate(assoc);
          setBiometricVerified(false);
        }}
        onAssociatesLoaded={(list) => setAssociates(list)}
        onVerified={(assoc) => {
          setActiveAssociate(assoc);
          setBiometricVerified(true);
        }}
        onClose={() => setBiometricOpen(false)}
      />

      <SmartLmsDrawer
        isOpen={lmsOpen}
        events={lmsEvents}
        onRefresh={() => {
          loadLmsFeed();
          setSeenEventCount(lmsEvents.length);
        }}
        onClose={() => {
          setSeenEventCount(lmsEvents.length);
          setLmsOpen(false);
        }}
      />

      <EncryptionProofDrawer
        isOpen={encryptionOpen}
        role={role}
        onClose={() => setEncryptionOpen(false)}
      />
    </div>
  );
}

export default App;
