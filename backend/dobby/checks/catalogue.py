"""Every check there is, in the order people see them.

To add one: write its class in `kinds/` and list it here.
"""

from .kinds import (
    across,
    analysis,
    citations,
    confidence,
    cut_text,
    designs,
    documents,
    every_file,
    experiments,
    links,
    monitoring,
    processes,
    reviews,
    slides,
    software,
    spreadsheets,
    support,
)
from .registry import Registry

REGISTRY = Registry(
    (
        reviews.RequestAnswered(),
        reviews.RequirementMet(),
        # Every deliverable
        every_file.FileOpens(),
        every_file.NothingUnfinished(),
        every_file.DoesNotVouchForItself(),
        every_file.LockedWordingKept(),
        every_file.NothingCutToPass(),
        citations.CitationsLocated(),
        citations.FiguresMatchSources(),
        citations.QuotationsExact(),
        support.FactsAreCited(),
        support.CitationsSupport(),
        support.ConclusionsFollow(),
        support.ConflictsDisclosed(),
        confidence.ConfidenceHasABasis(),
        # By kind
        documents.PagesReadWell(),
        documents.HeadingsInOrder(),
        documents.TablesAreWhole(),
        links.LinksLeadSomewhere(),
        slides.SlidesLaidOut(),
        slides.SlidesLegible(),
        slides.SlidesComplete(),
        slides.SlideNotesPresent(),
        spreadsheets.NoFormulaErrors(),
        spreadsheets.FormulasNotTypedOver(),
        spreadsheets.InputsDriveResults(),
        spreadsheets.TotalsReconcile(),
        spreadsheets.UnitsAndDatesClean(),
        cut_text.TextNotCutOff(),
        analysis.RecordsAccountedFor(),
        analysis.TotalsRecomputed(),
        software.StartsUp(),
        software.TestsPass(),
        software.NothingBroken(),
        software.UntestedPartsNamed(),
        designs.OpensInBrowser(),
        designs.AccessibleBasics(),
        designs.InteractionsWork(),
        designs.MediaPlays(),
        experiments.SameResultAgain(),
        experiments.ConditionsRecorded(),
        monitoring.MonitoringIsSet(),
        # The job as a whole
        processes.ActionsAsApproved(),
        processes.SaysOnlyWhatHappened(),
        processes.PrivateStaysInside(),
        across.FactsAgree(),
        across.SourcesAllowed(),
        across.SuppliedFilesRead(),
        reviews.ReadsWell(),
    )
)
