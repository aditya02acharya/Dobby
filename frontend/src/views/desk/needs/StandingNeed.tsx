import { Link } from "@tanstack/react-router";
import { afterwards } from "@/api/afterwards";
import { useSaveStanding, useStanding } from "@/api/standing";
import { Button } from "@/components/Button";
import { Problem } from "@/components/Said";
import { writeOf } from "@/lib/standing";
import type { NeedProps } from "./Needs";
import styles from "./Needs.module.css";

/** Work that repeats and that Dobby paused by itself. */
export function StandingNeed({ item, onSettled }: NeedProps) {
  const work = useStanding().data?.find((each) => each.id === item.id);
  const save = useSaveStanding();
  const turn = (active: boolean) => {
    if (work) afterwards(save.mutateAsync({ id: work.id, work: { ...writeOf(work), active } }), () => onSettled(active ? "It is on again." : "It stays off."));
  };
  return (
    <>
      {item.detail && <p>{item.detail}</p>}
      <div className={styles.acts}>
        <Button busy={!work || save.isPending} onClick={() => turn(true)}>
          Turn it on
        </Button>
        <Button busy={!work || save.isPending} onClick={() => turn(false)}>
          Leave it off
        </Button>
        <Link to="/standing" search={{ work: item.id }}>
          Look at it
        </Link>
      </div>
      {save.error && <Problem error={save.error} />}
    </>
  );
}
