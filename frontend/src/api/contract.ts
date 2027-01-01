// Generated from backend/dobby/contract by `npm run codegen`. Do not edit.

export type paths = Record<string, never>;
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /**
         * @description What a ready answer to a question about an ended job does.
         * @enum {string}
         */
        Act: "settle" | "change" | "hand_over" | "propose" | "go_on" | "happened" | "did_not_happen";
        /** @description An effect outside the workspace. Approval binds to `fingerprint`; what runs is these exact bytes. */
        Action: {
            id: string;
            tool: string;
            verb: components["schemas"]["Verb"];
            title: string;
            destination: string;
            /** @default  */
            destination_note: string;
            /** @default  */
            terms: string;
            payload: {
                [key: string]: unknown;
            };
            /** @default  */
            preview: string;
            fingerprint: string;
            status: components["schemas"]["ActionStatus"];
            /** @default false */
            reversible: boolean;
            /** @default  */
            reason: string;
            /** @default [] */
            exposure: string[];
            /** Format: date-time */
            proposed_at: string;
            /** @default null */
            expires_at: string | null;
            /** @default null */
            decided_by: string | null;
            /** @default null */
            decided_at: string | null;
            /** @default  */
            guidance: string;
            /** @default  */
            receipt: string;
            /** @default null */
            replaces_id: string | null;
            /** @default [] */
            changes: components["schemas"]["ActionChange"][];
        };
        ActionChange: {
            field: string;
            before: string;
            after: string;
        };
        ActionDecision: {
            approve: boolean;
            fingerprint: string;
            /** @default  */
            guidance?: string;
        };
        /** @enum {string} */
        ActionStatus: "proposed" | "approved" | "denied" | "voided" | "expired" | "executing" | "confirmed" | "failed" | "unknown";
        /** @description A question that only a person can settle. */
        Ask: {
            id: string;
            text: string;
            /** @default  */
            look_for: string;
            /** @default  */
            run: string;
            /** @default [] */
            answers: components["schemas"]["ReadyAnswer"][];
            /** @default false */
            only_they_have_it: boolean;
            /** @default [] */
            spots: components["schemas"]["Spot"][];
            /** @default [] */
            passages: components["schemas"]["Passage"][];
            /** @default [] */
            clause_ids: string[];
            covers: string[];
            /** @default [] */
            may_answer: string[];
            /** @default null */
            given: components["schemas"]["Given"] | null;
        };
        /** @description An answer to an `Ask`: one of the ready ones, or words and files. */
        AskAnswer: {
            /** @default null */
            answer?: number | null;
            /** @default  */
            words?: string;
            /** @default [] */
            materials?: components["schemas"]["MaterialIn"][];
            /** @default false */
            for_later_runs?: boolean;
        };
        /**
         * @description Something that stands still until a person does something. Computed from records, never
         *     stored.
         */
        Attention: {
            id: string;
            kind: string;
            job_id: string | null;
            job_title: string;
            text: string;
            /** @default  */
            detail: string;
            /** @default true */
            may_answer: boolean;
            /** Format: date-time */
            since: string;
            /** @default null */
            question: components["schemas"]["Question"] | null;
            /** @default null */
            action: components["schemas"]["Action"] | null;
            /** @default null */
            suggested_limit_usd: string | null;
        };
        /** @description What the job needs did not answer, or something broke. It tries again by itself. */
        Away: {
            /** @enum {string} */
            with: "model" | "sandbox" | "";
            /** Format: date-time */
            since: string;
            /** Format: date-time */
            tries_again_at: string;
        };
        Brief: {
            /** @default 0 */
            version: number;
            /** @default  */
            purpose: string;
            /** @default  */
            audience: string;
            /** @default  */
            success: string;
            /** @default [] */
            clauses: components["schemas"]["Clause"][];
        };
        Capability: {
            value: boolean | null;
            provenance: components["schemas"]["Provenance"];
            /** @default null */
            said: boolean | null;
            /** @default unknown */
            said_by: components["schemas"]["Provenance"];
            /** @default  */
            note: string;
        };
        ChangedFile: {
            path: string;
            status: string;
            added: number;
            removed: number;
            /** @default [] */
            lines: components["schemas"]["ChangedLine"][];
            /** @default false */
            runs_by_itself: boolean;
        };
        ChangedLine: {
            kind: string;
            before: number | null;
            after: number | null;
            text: string;
        };
        /** @description What a round changed in one file. */
        ChangedPassages: {
            deliverable_id: string;
            before: number | null;
            after: number;
            /** @default 0 */
            changed: number;
            /** @default 0 */
            of: number;
            /** @default [] */
            first: string[];
        };
        Check: {
            id: string;
            name: string;
            /** @default  */
            description: string;
            method: components["schemas"]["CheckMethod"];
            status: components["schemas"]["CheckStatus"];
            /** @default true */
            required: boolean;
            /** @default null */
            clause_id: string | null;
            /** @default null */
            deliverable_id: string | null;
            /** @default null */
            version: number | null;
            /** @default  */
            summary: string;
            /** @default [] */
            proofs: components["schemas"]["Proof"][];
            /** @default null */
            ran_at: string | null;
            /** @default 0 */
            attempts: number;
            /** @default null */
            waived_by: string | null;
            /** @default null */
            waived_reason: string | null;
            /** @default  */
            reviewer: string;
            /** @default false */
            same_model_review: boolean;
            /** @default  */
            shows: string;
            /** @default [] */
            not_tried: string[];
            /** @default null */
            accepted_in: number | null;
            /** @default  */
            accepted_finding: string;
            /** @default  */
            objection: string;
            /** @default false */
            judged_again: boolean;
            /** @default null */
            was: components["schemas"]["CheckStatus"] | null;
        };
        /** @enum {string} */
        CheckMethod: "code" | "review";
        /** @enum {string} */
        CheckStatus: "not_run" | "running" | "passed" | "failed" | "could_not_run" | "waived" | "stale";
        CheckWaiver: {
            reason: string;
            /** @default [] */
            also?: string[];
        };
        /** @description What comes out is computed whenever it is read, never stored and never taken from a model. */
        Choice: {
            id: string;
            number: number;
            question: string;
            /** @default false */
            of_people: boolean;
            criteria: components["schemas"]["ChoiceCriterion"][];
            options: components["schemas"]["ChoiceOption"][];
            /** @default null */
            winner: string | null;
            /** @default false */
            close: boolean;
            result: string;
            /** @default  */
            because: string;
            /** @default  */
            would_change: string;
            /** @default  */
            instead: string;
            /** @default  */
            text_says: string;
            /** @default null */
            question_id: string | null;
            /** Format: date-time */
            changed_at: string;
        };
        ChoiceCriterion: {
            name: string;
            /** @default  */
            limit: string;
            importance: components["schemas"]["Importance"];
            /** @default  */
            said: string;
            /** @default  */
            set_by: string;
            /** @default null */
            limit_at: number | null;
            /** @default null */
            less_is_better: boolean | null;
        };
        ChoiceOption: {
            name: string;
            values: components["schemas"]["ChoiceValue"][];
            /** @default  */
            out: string;
            /** @default  */
            beaten_by: string;
        };
        ChoiceValue: {
            text: string;
            /** @default null */
            claim: number | null;
            /** @default  */
            reason: string;
            /** @default [] */
            at: number[];
        };
        /** @description Referenced from deliverable text as a footnote marker, `[^c12]` for number 12. */
        Claim: {
            id: string;
            number: number;
            text: string;
            kind: components["schemas"]["ClaimKind"];
            /** @default  */
            working: string;
            /** @default [] */
            inputs: number[];
            /** @default [] */
            guesses: string[];
            /** @default [] */
            warnings: string[];
            /** @default [] */
            deliverable_ids: string[];
            /** @default [] */
            evidence: components["schemas"]["Evidence"][];
        };
        /** @enum {string} */
        ClaimKind: "finding" | "estimate" | "interpretation" | "calculation" | "unknown";
        /**
         * @description The words of a deliverable that a claim stands behind: from the previous marker or the start
         *     of the sentence up to the claim's own marker.
         *
         *     Offsets into `DeliverableContent.text`, in UTF-16 units, which is how JavaScript counts.
         */
        ClaimMark: {
            claim_number: number;
            start: number;
            end: number;
            marker_end: number;
        };
        Clause: {
            id: string;
            number: number;
            text: string;
            origin: components["schemas"]["ClauseOrigin"];
            /** @default true */
            required: boolean;
            /** @default true */
            active: boolean;
            /** @default  */
            how_checked: string;
            /** @default [] */
            deliverable_ids: string[];
            /** @default  */
            words: string;
            /** @default null */
            command_id: string | null;
            /** @default 1 */
            round: number;
            /** @default [] */
            changed_by: components["schemas"]["SaidLater"][];
            /** @default null */
            changes: components["schemas"]["Effect"] | null;
            /** @default  */
            why: string;
            /** @default  */
            kept_by: string;
        };
        /** @description Edit, confirm (say yes to an assumption), add (no id in the path) or withdraw a clause. */
        ClauseEdit: {
            /** @default null */
            text?: string | null;
            /** @default null */
            required?: boolean | null;
            /** @default null */
            active?: boolean | null;
            /** @default false */
            confirm?: boolean;
            /** @default null */
            unchanged_by?: string | null;
        };
        /**
         * @description Who worded a line. Whether a person said something is decided in `sources.said`.
         * @enum {string}
         */
        ClauseOrigin: "read" | "written" | "confirmed" | "kept" | "assumed";
        CodeChanges: {
            against: string;
            files: components["schemas"]["ChangedFile"][];
            /** @default false */
            shortened: boolean;
        };
        Command: {
            id: string;
            number: number;
            kind: components["schemas"]["CommandKind"];
            timing: components["schemas"]["CommandTiming"];
            /** @default  */
            text: string;
            /** @default false */
            put_together: boolean;
            /** @default null */
            clause_id: string | null;
            /** @default null */
            deliverable_id: string | null;
            /** @default  */
            passage: string;
            status: components["schemas"]["CommandStatus"];
            by: string;
            /** Format: date-time */
            at: string;
            /** @default null */
            applied_at: string | null;
            /** @default null */
            applied_at_step: number | null;
            /** @default [] */
            materials: string[];
            /** @default [] */
            places: components["schemas"]["Place"][];
            /** @default 1 */
            round: number;
            /** @default null */
            strand_id: string | null;
            /** @default in_force */
            standing: components["schemas"]["Standing"];
            /** @default [] */
            lines: number[];
            /** @default [] */
            read_by: components["schemas"]["ReadBy"][];
            /** @default [] */
            handed_back: string[];
            /** @default [] */
            releases: string[];
        };
        CommandCreate: {
            kind: components["schemas"]["CommandKind"];
            /** @default after_step */
            timing?: components["schemas"]["CommandTiming"];
            /** @default  */
            text?: string;
            /** @default null */
            clause_id?: string | null;
            /** @default null */
            deliverable_id?: string | null;
            /** @default  */
            passage?: string;
            /** @default [] */
            materials?: components["schemas"]["MaterialIn"][];
            /** @default [] */
            places?: components["schemas"]["PlaceInput"][];
            /** @default null */
            strand_id?: string | null;
            /** @default null */
            limits?: components["schemas"]["LimitsInput"] | null;
            /** @default null */
            model?: string | null;
            /** @default null */
            review_model?: string | null;
            /** @default null */
            from_round?: number | null;
            /** @default now */
            keep?: string;
            /** @default [] */
            releases?: string[];
        };
        /** @description What became of an instruction. None leaves it as it is. */
        CommandEdit: {
            /** @default null */
            withdrawn?: boolean | null;
            /** @default null */
            covered?: boolean | null;
        };
        /** @enum {string} */
        CommandKind: "steer" | "pause" | "resume" | "finish" | "cancel" | "revise";
        /** @enum {string} */
        CommandStatus: "received" | "applied" | "superseded" | "withdrawn";
        /** @enum {string} */
        CommandTiming: "now" | "after_step";
        Conflict: {
            id: string;
            summary: string;
            /** @default  */
            effect: string;
            /** @default [] */
            claim_ids: string[];
            /** @default [] */
            source_ids: string[];
            /** @default [] */
            positions: components["schemas"]["ConflictPosition"][];
            /** @default false */
            resolved: boolean;
            /** @default  */
            resolution: string;
            /** @default  */
            settled_by: string;
        };
        /** @description What one side of a disagreement says. */
        ConflictPosition: {
            value: string;
            /** @default null */
            source_id: string | null;
            /** @default null */
            deliverable_id: string | null;
            /** @default  */
            note: string;
        };
        /** @description An MCP server. Its tools stay quarantined until a person accepts their exact definitions. */
        Connection: {
            id: string;
            name: string;
            url: string;
            status: string;
            /** @default  */
            status_detail: string;
            /** @default [] */
            tools: components["schemas"]["ConnectionTool"][];
        };
        ConnectionTool: {
            name: string;
            description: string;
            verb: components["schemas"]["Verb"];
            accepted: boolean;
            /** @default false */
            changed: boolean;
            /** @default [] */
            changes: components["schemas"]["ActionChange"][];
            /** @default  */
            definition_hash: string;
            /** @default {} */
            input_schema: {
                [key: string]: unknown;
            };
            /** @default  */
            claims: string;
        };
        ConnectionToolEdit: {
            /** @default null */
            accepted?: boolean | null;
            /** @default null */
            verb?: components["schemas"]["Verb"] | null;
            /** @default null */
            definition_hash?: string | null;
        };
        ConnectionWrite: {
            name: string;
            url: string;
            /** @default null */
            token?: string | null;
        };
        /** @enum {string} */
        CostBasis: "reported" | "computed" | "unknown";
        /** @description How much of an item was read, counted from the records. */
        Coverage: {
            /** @default  */
            words: string;
            /** @default 0 */
            shown: number;
            /** @default 0 */
            of: number;
            /** @default false */
            by_program: boolean;
        };
        Decision: {
            id: string;
            text: string;
            rationale: string;
            by: string;
            /** Format: date-time */
            at: string;
        };
        Deliverable: {
            id: string;
            kind: components["schemas"]["DeliverableKind"];
            title: string;
            filename: string;
            media_type: string;
            /** @default 0 */
            current_version: number;
            /** @default [] */
            versions: components["schemas"]["DeliverableVersion"][];
            /** @default [] */
            locked: components["schemas"]["LockedPassage"][];
            /** @default null */
            stale_reason: string | null;
            /** @default [] */
            formats: string[];
            /** @default null */
            base: string | null;
            /** @default null */
            look: string | null;
            /** @default false */
            repairs: boolean;
            /** @default [] */
            covers: string[];
            /** @default null */
            same_as: string | null;
            /** @default here */
            used: components["schemas"]["Used"];
            /** @default  */
            beside: string;
        };
        /** @description Text of one version, when it has any. Binary files are viewed through rendered pages. */
        DeliverableContent: {
            deliverable_id: string;
            version: number;
            media_type: string;
            text: string | null;
            /** @default [] */
            marks: components["schemas"]["ClaimMark"][];
            /** @default [] */
            sheet: components["schemas"]["SheetPreview"][];
        };
        /**
         * @description The rows of the specification's deliverable table (section 7). What a result is, and not what
         *     it looks like: that follows from its file, and from where it is `Used`.
         * @enum {string}
         */
        DeliverableKind: "answer" | "document" | "slides" | "spreadsheet" | "analysis" | "software" | "process" | "design" | "experiment" | "monitoring" | "interactive";
        DeliverableVersion: {
            number: number;
            author: string;
            /** @default  */
            note: string;
            /** Format: date-time */
            created_at: string;
            size_bytes: number;
            sha256: string;
            /** @default 0 */
            page_count: number;
            /** @default  */
            render_note: string;
        };
        Desk: {
            /** Format: date-time */
            at: string;
            attention: components["schemas"]["Attention"][];
            running: components["schemas"]["JobCard"][];
            finished: components["schemas"]["JobCard"][];
            /** @default null */
            stopped_since: string | null;
            day_spent_usd: string;
            /** @default null */
            day_limit_usd: string | null;
            /** @default null */
            typical: components["schemas"]["TypicalCost"] | null;
            ready: boolean;
            /** @default false */
            demo: boolean;
        };
        /** @description Consecutive words that two versions share or not. All `after` joined give the new text. */
        DiffPart: {
            kind: string;
            /** @default  */
            before: string;
            /** @default  */
            after: string;
        };
        Digest: {
            /** @default [] */
            asks: components["schemas"]["Ask"][];
            /** @default [] */
            still_to_do: components["schemas"]["StillToDo"][];
            /** @default [] */
            look_at: components["schemas"]["LookAt"][];
            /** @default [] */
            minor: components["schemas"]["Minor"][];
            /** @default  */
            came_of_it: string;
        };
        /**
         * @description What would come out differently if a guess were wrong, the heaviest first.
         * @enum {string}
         */
        Effect: "recipient" | "cost" | "result" | "little";
        EffectiveLimits: {
            /** @default null */
            budget_usd: string | null;
            /** @default true */
            budget_firm: boolean;
            /** @default null */
            deadline_at: string | null;
            /** @default null */
            working_minutes: number | null;
            /** @default open */
            source_mode: components["schemas"]["SourceMode"];
            /** @default null */
            as_of: string | null;
            /** @default null */
            freshness_days: number | null;
            /** @default [] */
            allowed_domains: string[];
            /** @default [] */
            blocked_domains: string[];
            /** @default {} */
            permissions: {
                [key: string]: components["schemas"]["Permission"];
            };
            /** @default [] */
            allowed_models: string[];
            /** @default false */
            allow_unknown_price: boolean;
            /** @default true */
            require_no_training: boolean;
            /** @default [] */
            sources: components["schemas"]["LimitSource"][];
        };
        /**
         * @description Why the work stopped, whatever the checks then said about it.
         * @enum {string}
         */
        EndedBy: "handed_in" | "silent" | "stuck" | "finish" | "deadline" | "next_run" | "cancelled";
        /** @enum {string} */
        EntraCloud: "public" | "us_government" | "china";
        /** @description What every failed request returns. */
        ErrorBody: {
            error: components["schemas"]["ErrorDetail"];
        };
        ErrorDetail: {
            code: string;
            message: string;
            /** @default {} */
            detail: {
                [key: string]: unknown;
            };
        };
        Evidence: {
            id: string;
            source_id: string;
            quote: string;
            /** @default  */
            locator: string;
            /** @default null */
            start: number | null;
            /** @default null */
            end: number | null;
            /** @default  */
            before: string;
            /** @default  */
            after: string;
            located: components["schemas"]["Located"];
            /** @default not_judged */
            support: components["schemas"]["Support"];
            /** @default  */
            support_note: string;
            /** @default [] */
            warnings: string[];
            /** @default  */
            reviewer: string;
            /** @default false */
            same_model_review: boolean;
            /** @default  */
            judged_words: string;
        };
        /** @description A value used in more than one place, so that a change can be traced to its dependants. */
        Fact: {
            id: string;
            key: string;
            value: string;
            /** @default  */
            unit: string;
            /** @default null */
            claim_id: string | null;
            /** @default [] */
            deliverable_ids: string[];
            /** Format: date-time */
            changed_at: string;
        };
        FileInfo: {
            id: string;
            name: string;
            media_type: string;
            size_bytes: number;
            sha256: string;
            /** @default true */
            private: boolean;
            /** @default true */
            readable: boolean;
            /** @default  */
            note: string;
            /** Format: date-time */
            uploaded_at: string;
            /**
             * @default {
             *       "what": "",
             *       "unit": "",
             *       "total": 0,
             *       "missing": [],
             *       "not_runnable": [],
             *       "secrets": []
             *     }
             */
            receipt: components["schemas"]["Receipt"];
            /**
             * @default {
             *       "how": "uploaded",
             *       "job_id": null,
             *       "job_title": "",
             *       "deliverable_id": null,
             *       "version": null,
             *       "partial": false
             *     }
             */
            origin: components["schemas"]["FileOrigin"];
            /** @default false */
            has_look: boolean;
            /** @default [] */
            with_it: components["schemas"]["FileInfo"][];
        };
        FileOrigin: {
            /** @default uploaded */
            how: string;
            /** @default null */
            job_id: string | null;
            /** @default  */
            job_title: string;
            /** @default null */
            deliverable_id: string | null;
            /** @default null */
            version: number | null;
            /** @default false */
            partial: boolean;
        };
        /**
         * @description Why a job is not complete. `text` and `to_do` are what a person reads who decides about it,
         *     a plain sentence each; `finding` and `resolution` are exact, for *Why* and for a model.
         */
        Gap: {
            text: string;
            /** @default  */
            to_do: string;
            /** @default  */
            finding: string;
            /** @default null */
            clause_id: string | null;
            /** @default null */
            check_id: string | null;
            /** @default [] */
            also: string[];
            /** @default  */
            resolution: string;
        };
        Gateway: {
            id: string;
            name: string;
            preset: string;
            base_url: string;
            /** @default  */
            key_hint: string;
            /** @default {} */
            headers: {
                [key: string]: string;
            };
            /** @default  */
            data_policy: string;
            /** @default true */
            no_training: boolean;
            /** @default true */
            keeps_from_training: boolean;
            /** @default false */
            zero_retention: boolean;
            /** @default [] */
            secret_headers: string[];
            sign_in: components["schemas"]["GatewaySignIn"];
            /** @default  */
            tested: string;
            status: string;
            /** @default  */
            status_detail: string;
            /** @default 0 */
            model_count: number;
            /** @default null */
            refreshed_at: string | null;
            /** @default false */
            is_demo: boolean;
        };
        GatewayPreset: {
            key: string;
            name: string;
            base_url: string;
            /** @default  */
            address_example: string;
            needs_key: boolean;
            /** @default [] */
            sign_ins: components["schemas"]["SignInMethod"][];
            /** @default [] */
            fields: components["schemas"]["PresetField"][];
            /** @default true */
            lists_models: boolean;
            /** @default  */
            privacy: string;
            /** @default  */
            note: string;
            /** @default  */
            warning: string;
            /** @default  */
            suggested_model: string;
            /** @default false */
            asked_each_time: boolean;
            /** @default false */
            on_own_machine: boolean;
        };
        /** @description How a gateway is signed in to, without any secret. Fields of other methods are empty. */
        GatewaySignIn: {
            method: components["schemas"]["SignInMethod"];
            /** @default  */
            access_key_id?: string;
            /** @default  */
            region?: string;
            /** @default  */
            account?: string;
            /** @default null */
            cloud?: components["schemas"]["EntraCloud"] | null;
            /** @default  */
            tenant_id?: string;
            /** @default  */
            token_url?: string;
            /** @default  */
            client_id?: string;
            /** @default  */
            scope?: string;
            /** @default  */
            audience?: string;
            /** @default false */
            uses_certificate?: boolean;
            /** @default null */
            secret_ends_on?: string | null;
            /** @default  */
            warning?: string;
            /** @default false */
            renews?: boolean;
            /** @default null */
            renewed_at?: string | null;
            /** @default null */
            renewal_works?: boolean | null;
            /** @default null */
            valid_minutes?: number | null;
            /** @default  */
            detail?: string;
        };
        /** @description Only the fields of its method are read. A secret that is None keeps the stored one. */
        GatewaySignInWrite: {
            method: components["schemas"]["SignInMethod"];
            /** @default  */
            access_key_id?: string;
            /** @default null */
            secret_access_key?: string | null;
            /** @default null */
            session_token?: string | null;
            /** @default  */
            region?: string;
            /** @default null */
            service_account?: string | null;
            /** @default public */
            cloud?: components["schemas"]["EntraCloud"];
            /** @default  */
            tenant_id?: string;
            /** @default  */
            token_url?: string;
            /** @default  */
            client_id?: string;
            /** @default null */
            client_secret?: string | null;
            /** @default null */
            certificate?: string | null;
            /** @default  */
            scope?: string;
            /** @default  */
            audience?: string;
            /** @default null */
            secret_ends_on?: string | null;
        };
        GatewayWrite: {
            name: string;
            /** @default custom */
            preset?: string;
            /** @default  */
            base_url?: string;
            /** @default {} */
            place?: {
                [key: string]: string;
            };
            /** @default null */
            api_key?: string | null;
            /** @default null */
            sign_in?: components["schemas"]["GatewaySignInWrite"] | null;
            /** @default {} */
            headers?: {
                [key: string]: string;
            };
            /** @default null */
            secret_headers?: {
                [key: string]: string | null;
            } | null;
            /** @default true */
            no_training?: boolean;
            /** @default false */
            zero_retention?: boolean;
        };
        /** @description The answer that somebody gave. */
        Given: {
            /** @default null */
            answer: number | null;
            /** @default  */
            words: string;
            /** @default [] */
            files: string[];
            by: string;
            /** Format: date-time */
            at: string;
            /** @default null */
            command_id: string | null;
        };
        /** @description An assumption that still holds only because nobody has said otherwise. */
        Guess: {
            ref: string;
            text: string;
            /** @default  */
            why: string;
            changes: components["schemas"]["Effect"];
            /** @default null */
            question_id: string | null;
            /** @default null */
            clause_id: string | null;
        };
        /** @description The API's own condition, for health checks. Readable without signing in. */
        Health: {
            ok: boolean;
            version: string;
            /** @default  */
            detail: string;
        };
        /**
         * @description How much a criterion counts for the person. Each step counts twice as much as the one
         *     before it.
         * @enum {string}
         */
        Importance: "none" | "little" | "some" | "much" | "most";
        ImportanceChange: {
            criterion: string;
            importance: components["schemas"]["Importance"];
        };
        JobCard: {
            id: string;
            title: string;
            request: string;
            mode: components["schemas"]["JobMode"];
            phase: components["schemas"]["Phase"];
            status: components["schemas"]["JobStatus"];
            /** @default  */
            activity: string;
            /** @default  */
            headline: string;
            model: string;
            requested_by: string;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
            /** @default null */
            finished_at: string | null;
            /** @default 0 */
            clauses_met: number;
            /** @default 0 */
            clauses_total: number;
            /** @default 0 */
            gaps: number;
            /** @default 0 */
            needs: number;
            /** @default [] */
            not_ready: string[];
            /** @default [] */
            not_checked: string[];
            spent_usd: string;
            /** @default null */
            limit_usd: string | null;
            /** @default 0 */
            failed_checks: number;
            /** @default null */
            deadline_at: string | null;
            /** @default false */
            unread: boolean;
            /** @default null */
            nothing_new_since: string | null;
            /** @default null */
            standing_id: string | null;
            /** @default [] */
            deliverable_kinds: components["schemas"]["DeliverableKind"][];
            /** @default 1 */
            round: number;
        };
        JobCreate: {
            request: string;
            /** @default [] */
            file_ids?: string[];
            /** @default [] */
            materials?: components["schemas"]["MaterialIn"][];
            /** @default null */
            model?: string | null;
            /** @default null */
            review_model?: string | null;
            /** @default null */
            limits?: components["schemas"]["LimitsInput"] | null;
            /** @default [] */
            viewers?: string[];
            /** @default [] */
            approvers?: string[];
        };
        JobDetail: {
            id: string;
            title: string;
            request: string;
            mode: components["schemas"]["JobMode"];
            phase: components["schemas"]["Phase"];
            status: components["schemas"]["JobStatus"];
            /** @default  */
            activity: string;
            /** @default  */
            headline: string;
            model: string;
            requested_by: string;
            /** Format: date-time */
            created_at: string;
            /** Format: date-time */
            updated_at: string;
            /** @default null */
            finished_at: string | null;
            /** @default 0 */
            clauses_met: number;
            /** @default 0 */
            clauses_total: number;
            /** @default 0 */
            gaps: number;
            /** @default 0 */
            needs: number;
            /** @default [] */
            not_ready: string[];
            /** @default [] */
            not_checked: string[];
            spent_usd: string;
            /** @default null */
            limit_usd: string | null;
            /** @default 0 */
            failed_checks: number;
            /** @default null */
            deadline_at: string | null;
            /** @default false */
            unread: boolean;
            /** @default null */
            nothing_new_since: string | null;
            /** @default null */
            standing_id: string | null;
            /** @default [] */
            deliverable_kinds: components["schemas"]["DeliverableKind"][];
            /** @default 1 */
            round: number;
            brief: components["schemas"]["Brief"];
            limits: components["schemas"]["EffectiveLimits"];
            /** @default [] */
            questions: components["schemas"]["Question"][];
            /** @default [] */
            guesses: components["schemas"]["Guess"][];
            /** @default [] */
            may_answer: string[];
            /** @default [] */
            deliverables: components["schemas"]["Deliverable"][];
            /** @default [] */
            sources: components["schemas"]["Source"][];
            /** @default [] */
            claims: components["schemas"]["Claim"][];
            /** @default [] */
            conflicts: components["schemas"]["Conflict"][];
            /** @default [] */
            facts: components["schemas"]["Fact"][];
            /** @default [] */
            choices: components["schemas"]["Choice"][];
            /** @default [] */
            checks: components["schemas"]["Check"][];
            /** @default [] */
            actions: components["schemas"]["Action"][];
            /** @default [] */
            milestones: components["schemas"]["Milestone"][];
            /** @default [] */
            decisions: components["schemas"]["Decision"][];
            /** @default [] */
            strands: components["schemas"]["Strand"][];
            /** @default [] */
            commands: components["schemas"]["Command"][];
            /** @default [] */
            files: components["schemas"]["FileInfo"][];
            /** @default [] */
            materials: components["schemas"]["Material"][];
            spend: components["schemas"]["SpendSummary"];
            time: components["schemas"]["TimeSummary"];
            /** @default null */
            stall: components["schemas"]["Stall"] | null;
            /** @default null */
            away: components["schemas"]["Away"] | null;
            /** @default null */
            outcome: components["schemas"]["Outcome"] | null;
            /** @default null */
            if_stopped_now: components["schemas"]["Outcome"] | null;
            /** @default null */
            news: string | null;
            /** @default null */
            verdict: components["schemas"]["Verdict"] | null;
            /** @default [] */
            kept_used: components["schemas"]["KeptUsed"][];
            /** @default null */
            suggestion: components["schemas"]["Suggestion"] | null;
            /** @default  */
            review_model: string;
            /** @default {} */
            prompt_versions: {
                [key: string]: string;
            };
            /** @default [] */
            viewers: string[];
            /** @default [] */
            approvers: string[];
            /** @default [] */
            rounds: components["schemas"]["Round"][];
            /** @default 0 */
            said_share: number;
        };
        /** @enum {string} */
        JobMode: "direct" | "substantial";
        /** @description Who else may see a job and who may approve its actions, by their ids. */
        JobPeople: {
            /** @default [] */
            viewers: string[];
            /** @default [] */
            approvers: string[];
        };
        /**
         * @description What a job is doing now. The last four are outcomes; only the completion gate writes them.
         * @enum {string}
         */
        JobStatus: "queued" | "running" | "waiting" | "paused" | "complete" | "partial" | "blocked" | "cancelled";
        /**
         * @description A sentence that Dobby goes by in later jobs. Advice: it changes no limit, permission or
         *     check, and what is said in a job counts more.
         */
        Kept: {
            id: string;
            text: string;
            about: components["schemas"]["KeptAbout"];
            /** @default [] */
            kinds: components["schemas"]["DeliverableKind"][];
            /** @default false */
            yours: boolean;
            /** @default false */
            everybody: boolean;
            /** @default false */
            offered: boolean;
            by: string;
            /** @default 1 */
            version: number;
            /** @default false */
            suggested: boolean;
            /** @default null */
            job_id: string | null;
            /** @default  */
            job_title: string;
            /** @default  */
            evidence: string;
            /** @default null */
            trial: components["schemas"]["Trial"] | null;
            /** @default null */
            last_used_at: string | null;
            /** Format: date-time */
            created_at: string;
        };
        /** @enum {string} */
        KeptAbout: "result" | "method";
        /** @description An answer to a run that also holds for later ones. */
        KeptAnswer: {
            question: string;
            answer: string;
            by: string;
            /** Format: date-time */
            at: string;
        };
        KeptRevert: {
            version: number;
        };
        /**
         * @description A kept sentence that the work goes by without being a line of the brief: a way of working,
         *     or anything that goes for a short answer.
         */
        KeptUsed: {
            id: string;
            text: string;
            /** @default  */
            by: string;
        };
        /** @description How a sentence read before, so that a change can be undone. */
        KeptVersion: {
            version: number;
            text: string;
            about: components["schemas"]["KeptAbout"];
            /** @default [] */
            kinds: components["schemas"]["DeliverableKind"][];
            author: string;
            /** Format: date-time */
            created_at: string;
        };
        KeptWrite: {
            text: string;
            /** @default result */
            about?: components["schemas"]["KeptAbout"];
            /** @default [] */
            kinds?: components["schemas"]["DeliverableKind"][];
            /** @default null */
            job_id?: string | null;
        };
        LearningReport: {
            checked_jobs: number;
            verified_completion: components["schemas"]["Rate"][];
            confident_errors: number;
            needless_refusals: number;
            /** @default null */
            cost_per_verified_usd: string | null;
            /** @default null */
            median_minutes: number | null;
            /** @default null */
            interruptions_per_job: number | null;
            /** @default null */
            approval_rate: number | null;
            /** @default [] */
            improver: components["schemas"]["Rate"][];
            /** @default [] */
            notes: string[];
        };
        Letters: {
            face: string;
            /** @default true */
            installed: boolean;
        };
        /** @description Names which layer set each limit, so the interface can say why it applies. */
        LimitSource: {
            field: string;
            layer: string;
            /** @default null */
            clause_id: string | null;
        };
        /** @description The limits in force. Each layer (organisation, person, job) may only narrow the one above. */
        Limits: {
            /** @default null */
            budget_usd: string | null;
            /** @default true */
            budget_firm: boolean;
            /** @default null */
            deadline_at: string | null;
            /** @default null */
            working_minutes: number | null;
            /** @default open */
            source_mode: components["schemas"]["SourceMode"];
            /** @default null */
            as_of: string | null;
            /** @default null */
            freshness_days: number | null;
            /** @default [] */
            allowed_domains: string[];
            /** @default [] */
            blocked_domains: string[];
            /** @default {} */
            permissions: {
                [key: string]: components["schemas"]["Permission"];
            };
            /** @default [] */
            allowed_models: string[];
            /** @default false */
            allow_unknown_price: boolean;
            /** @default true */
            require_no_training: boolean;
        };
        /** @description The limits in force. Each layer (organisation, person, job) may only narrow the one above. */
        LimitsInput: {
            /** @default null */
            budget_usd?: number | string | null;
            /** @default true */
            budget_firm?: boolean;
            /** @default null */
            deadline_at?: string | null;
            /** @default null */
            working_minutes?: number | null;
            /** @default open */
            source_mode?: components["schemas"]["SourceMode"];
            /** @default null */
            as_of?: string | null;
            /** @default null */
            freshness_days?: number | null;
            /** @default [] */
            allowed_domains?: string[];
            /** @default [] */
            blocked_domains?: string[];
            /** @default {} */
            permissions?: {
                [key: string]: components["schemas"]["Permission"];
            };
            /** @default [] */
            allowed_models?: string[];
            /** @default false */
            allow_unknown_price?: boolean;
            /** @default true */
            require_no_training?: boolean;
        };
        /**
         * @description Something happening now that is not stored, such as text while it is being written.
         *
         *     `data` replaces the previous one for the same job, kind and `strand_id`.
         */
        LiveEvent: {
            job_id: string;
            kind: string;
            data: {
                [key: string]: unknown;
            };
        };
        /**
         * @description Did the quoted passage occur in the stored source? Decided by code.
         * @enum {string}
         */
        Located: "exact" | "normalised" | "near" | "not_found";
        /** @description Text a person wrote or approved. Later agent versions must keep it verbatim. */
        LockedPassage: {
            id: string;
            text: string;
            /** @default  */
            reason: string;
            /** @default false */
            removed: boolean;
        };
        Look: {
            kind: string;
            way: string;
            /** @default [] */
            colours: components["schemas"]["LookColour"][];
            heading: components["schemas"]["Letters"];
            body: components["schemas"]["Letters"];
            /** @default 0 */
            ratio: number;
            /** @default [] */
            layouts: components["schemas"]["LookLayout"][];
            /** @default [] */
            notes: string[];
        };
        /** @description What a person must not read past. Nothing is wrong there. */
        LookAt: {
            head: string;
            /** @default  */
            short: string;
            /** @default  */
            note: string;
            /** @default null */
            act_by: string | null;
            /** @default null */
            spot: components["schemas"]["Spot"] | null;
            /** @default [] */
            covers: string[];
        };
        /** @description Where a layout puts something, as shares of its width and height. */
        LookBox: {
            role: string;
            x: number;
            y: number;
            w: number;
            h: number;
        };
        LookColour: {
            name: string;
            value: string;
        };
        LookLayout: {
            name: string;
            background: string;
            boxes: components["schemas"]["LookBox"][];
        };
        /** @description A file as one item of a job. Its letter never changes and is never given to another one. */
        Material: {
            id: string;
            name: string;
            media_type: string;
            size_bytes: number;
            sha256: string;
            /** @default true */
            private: boolean;
            /** @default true */
            readable: boolean;
            /** @default  */
            note: string;
            /** Format: date-time */
            uploaded_at: string;
            /**
             * @default {
             *       "what": "",
             *       "unit": "",
             *       "total": 0,
             *       "missing": [],
             *       "not_runnable": [],
             *       "secrets": []
             *     }
             */
            receipt: components["schemas"]["Receipt"];
            /**
             * @default {
             *       "how": "uploaded",
             *       "job_id": null,
             *       "job_title": "",
             *       "deliverable_id": null,
             *       "version": null,
             *       "partial": false
             *     }
             */
            origin: components["schemas"]["FileOrigin"];
            /** @default false */
            has_look: boolean;
            /** @default [] */
            with_it: components["schemas"]["FileInfo"][];
            letter: string;
            path: string;
            /** @default  */
            group: string;
            use: components["schemas"]["MaterialUse"];
            use_origin: components["schemas"]["UseOrigin"];
            quotable: boolean;
            /** @default false */
            show_secrets: boolean;
            /** @default [] */
            rules: components["schemas"]["Rule"][];
            /**
             * @default {
             *       "words": "",
             *       "shown": 0,
             *       "of": 0,
             *       "by_program": false
             *     }
             */
            covered: components["schemas"]["Coverage"];
            /** @default null */
            replaced_by: string | null;
            /** Format: date-time */
            added_at: string;
            /** @default null */
            command_id: string | null;
        };
        /** @description None leaves it as it is. */
        MaterialChange: {
            /** @default null */
            use?: components["schemas"]["MaterialUse"] | null;
            /** @default null */
            quotable?: boolean | null;
            /** @default null */
            show_secrets?: boolean | null;
            /** @default null */
            removed?: boolean | null;
        };
        /** @description A file that is handed over to a job. */
        MaterialIn: {
            file_id: string;
            /** @default null */
            use?: components["schemas"]["MaterialUse"] | null;
            /** @default null */
            guess?: components["schemas"]["MaterialUse"] | null;
            /** @default null */
            quotable?: boolean | null;
            /** @default  */
            group?: string;
            /** @default null */
            replaces?: string | null;
            /** @default null */
            letter?: string | null;
            /** @default null */
            show_secrets?: boolean | null;
        };
        /**
         * @description What a person handed something over for. Code enforces each of them.
         * @enum {string}
         */
        MaterialUse: "facts" | "change" | "look" | "follow" | "background";
        /** @description A file inside a project. */
        Member: {
            path: string;
            size_bytes: number;
        };
        /** @description An outcome reached, described as a result and never as activity. */
        Milestone: {
            id: string;
            text: string;
            /** Format: date-time */
            at: string;
        };
        /** @description Nothing anybody has to do. */
        Minor: {
            text: string;
            /** @default [] */
            findings: string[];
            /** @default [] */
            covers: string[];
        };
        /** @description Something in the file that Dobby could not read or use. */
        Missing: {
            text: string;
            /** @default  */
            act: string;
        };
        /** @description None leaves that model as it is. */
        ModelChange: {
            /** @default null */
            model: string | null;
            /** @default null */
            review_model: string | null;
        };
        ModelEdit: {
            /** @default null */
            input_usd_per_million?: number | string | null;
            /** @default null */
            output_usd_per_million?: number | string | null;
            /** @default null */
            cached_usd_per_million?: number | string | null;
            /** @default null */
            context_tokens?: number | null;
            /** @default null */
            working_tokens?: number | null;
            /** @default null */
            profile?: components["schemas"]["Profile"] | null;
            /** @default null */
            makes_pages?: boolean | null;
            /** @default null */
            wire?: string | null;
            /** @default null */
            enabled?: boolean | null;
        };
        ModelInfo: {
            ref: string;
            gateway_id: string;
            gateway_name: string;
            model_id: string;
            name: string;
            /** @default  */
            family: string;
            /** @default null */
            context_tokens: number | null;
            /** @default null */
            working_tokens: number | null;
            /** @default null */
            max_output_tokens: number | null;
            /** @default null */
            input_usd_per_million: string | null;
            /** @default null */
            output_usd_per_million: string | null;
            /** @default null */
            cached_usd_per_million: string | null;
            /** @default unknown */
            price_provenance: components["schemas"]["Provenance"];
            /** @default unknown */
            context_provenance: components["schemas"]["Provenance"];
            tools: components["schemas"]["Capability"];
            structured_output: components["schemas"]["Capability"];
            vision: components["schemas"]["Capability"];
            reasoning: components["schemas"]["Capability"];
            parallel_tools: components["schemas"]["Capability"];
            profile: components["schemas"]["Profile"];
            /** @default unknown */
            profile_provenance: components["schemas"]["Provenance"];
            /** @default false */
            makes_pages: boolean;
            /** @default unknown */
            makes_pages_provenance: components["schemas"]["Provenance"];
            wire: string;
            /** @default unknown */
            wire_provenance: components["schemas"]["Provenance"];
            /** @default null */
            probed_at: string | null;
            /** @default [] */
            probe_notes: string[];
            /** @default true */
            enabled: boolean;
        };
        /** @enum {string} */
        NotifyWhen: "always" | "on_change" | "on_problem";
        /** @description The outer bound. No person, job, document or kept sentence can widen it. */
        OrganisationPolicy: {
            max_job_usd: string | null;
            max_day_usd: string | null;
            permissions: {
                [key: string]: components["schemas"]["Permission"];
            };
            /** @default [] */
            allowed_domains: string[];
            /** @default [] */
            blocked_domains: string[];
            /** @default [] */
            allowed_models: string[];
            /** @default true */
            require_no_training: boolean;
            /** @default null */
            job_retention_days: number | null;
            /** @default null */
            memory_retention_days: number | null;
        };
        /** @description The outer bound. No person, job, document or kept sentence can widen it. */
        OrganisationPolicyInput: {
            max_job_usd: number | string | null;
            max_day_usd: number | string | null;
            permissions: {
                [key: string]: components["schemas"]["Permission"];
            };
            /** @default [] */
            allowed_domains?: string[];
            /** @default [] */
            blocked_domains?: string[];
            /** @default [] */
            allowed_models?: string[];
            /** @default true */
            require_no_training?: boolean;
            /** @default null */
            job_retention_days?: number | null;
            /** @default null */
            memory_retention_days?: number | null;
        };
        Outcome: {
            status: components["schemas"]["JobStatus"];
            headline: string;
            /** @default handed_in */
            ended_by: components["schemas"]["EndedBy"];
            /** @default  */
            summary: string;
            /** @default [] */
            gaps: components["schemas"]["Gap"][];
            /** @default [] */
            guesses: components["schemas"]["Guess"][];
            /** @default [] */
            sent: string[];
            /** @default [] */
            disclosures: string[];
            /** @default  */
            said: string;
            /** @default [] */
            shown: string[];
            /** @default [] */
            not_tried: string[];
            /** @default [] */
            usual: string[];
            /**
             * @default {
             *       "asks": [],
             *       "still_to_do": [],
             *       "look_at": [],
             *       "minor": [],
             *       "came_of_it": ""
             *     }
             */
            digest: components["schemas"]["Digest"];
            /** Format: date-time */
            decided_at: string;
        };
        /** @description Something to compare before answering, word for word. */
        Passage: {
            title: string;
            /** @default  */
            about: string;
            /** @default  */
            text: string;
            /** @default [] */
            lit: [
                number,
                number
            ][];
            /** @default null */
            source_id: string | null;
            /** @default null */
            action_id: string | null;
            /** @default  */
            url: string;
        };
        /** @description Wording that is there already and has to stay as it is. */
        PassageLock: {
            text: string;
        };
        PastedSecret: {
            /** Format: password */
            text: string;
        };
        /** @description The beginning of a file, for a person who opens its row. */
        Peek: {
            kind: string;
            /** @default  */
            text: string;
            /** @default [] */
            sheets: components["schemas"]["SheetPreview"][];
            /** @default [] */
            members: components["schemas"]["Member"][];
            /** @default 0 */
            more: number;
        };
        /** @enum {string} */
        Permission: "allow" | "ask" | "deny";
        Person: {
            id: string;
            name: string;
            role: components["schemas"]["Role"];
            has_passcode: boolean;
            /** Format: date-time */
            created_at: string;
        };
        PersonWrite: {
            name: string;
            role: components["schemas"]["Role"];
            /** @default null */
            passcode?: string | null;
        };
        /**
         * @description Where a job is in its life. Only the engine moves a job between phases.
         * @enum {string}
         */
        Phase: "triage" | "brief" | "work" | "check" | "done";
        /** @description Something a person pointed at in a result. */
        Place: {
            kind: string;
            /** @default  */
            words: string;
            /** @default  */
            path: string;
            /** @default null */
            start: number | null;
            /** @default null */
            end: number | null;
            /** @default  */
            cells: string;
            /** @default  */
            selector: string;
            /** @default [] */
            steps: string[];
        };
        /** @description Something a person pointed at in a result. */
        PlaceInput: {
            kind: string;
            /** @default  */
            words?: string;
            /** @default  */
            path?: string;
            /** @default null */
            start?: number | null;
            /** @default null */
            end?: number | null;
            /** @default  */
            cells?: string;
            /** @default  */
            selector?: string;
            /** @default [] */
            steps?: string[];
        };
        /** @description A part of a preset's address that the person fills in, sent back in `GatewayWrite.place`. */
        PresetField: {
            name: string;
            label: string;
            example: string;
            /** @default  */
            default: string;
            /** @default true */
            required: boolean;
        };
        /**
         * @description How much scaffolding a model gets. Gates and checks are identical for both.
         * @enum {string}
         */
        Profile: "lean" | "guided";
        ProjectText: {
            path: string;
            text: string | null;
            size_bytes: number;
        };
        /** @description Naming the shipped version goes back to it. */
        PromptActivate: {
            version: string;
            /** @default  */
            model?: string;
        };
        PromptVersion: {
            name: string;
            version: string;
            active: boolean;
            origin: string;
            text: string;
            /** @default null */
            score: number | null;
            /** @default null */
            baseline_score: number | null;
            /** @default 0 */
            cases: number;
            /** @default  */
            note: string;
            /** @default  */
            model: string;
            /** Format: date-time */
            created_at: string;
        };
        /** @description Something a person can open to see why a check has its status. */
        Proof: {
            label: string;
            kind: string;
            /** @default  */
            content: string;
            /** @default null */
            deliverable_id: string | null;
            /** @default null */
            version: number | null;
            /** @default null */
            page: number | null;
        };
        /**
         * @description Where a fact about a model came from.
         * @enum {string}
         */
        Provenance: "gateway" | "catalog" | "probe" | "learned" | "person" | "unknown";
        /** @description An open point: something nobody had said. Without an assumption, the job waits for it. */
        Question: {
            id: string;
            number: number;
            text: string;
            why: string;
            /** @default [] */
            options: string[];
            /** @default  */
            assumption: string;
            changes: components["schemas"]["Effect"];
            /** @default null */
            clause_id: string | null;
            asked: boolean;
            /** @default null */
            answer: string | null;
            /** @default false */
            agreed: boolean;
            /** Format: date-time */
            asked_at: string;
            /** @default null */
            answered_at: string | null;
        };
        QuestionAnswer: {
            answer: string;
            /** @default false */
            for_later_runs?: boolean;
            /** @default [] */
            materials?: components["schemas"]["MaterialIn"][];
        };
        /** @description What it is a rate of: all work, one model, one kind of work or one version of a prompt. */
        Rate: {
            label: string;
            /** @default  */
            model: string;
            /** @default  */
            deliverable_kind: string;
            /** @default  */
            version: string;
            /** @default  */
            on: string;
            successes: number;
            total: number;
            /** @default null */
            low: number | null;
            /** @default null */
            high: number | null;
            enough: boolean;
        };
        /** @description An agent that has answered with an instruction before it. */
        ReadBy: {
            strand_id: string;
            name: string;
            step: number;
        };
        ReadyAnswer: {
            label: string;
            follows: string;
            act: components["schemas"]["Act"];
            /** @default  */
            does: string;
            /** @default  */
            says: string;
            /** @default [] */
            shows: components["schemas"]["Shows"][];
            /** @default  */
            reason: string;
        };
        /** @description What Dobby found in a file when it arrived. */
        Receipt: {
            /** @default  */
            what: string;
            /** @default  */
            unit: string;
            /** @default 0 */
            total: number;
            /** @default [] */
            missing: components["schemas"]["Missing"][];
            /** @default [] */
            not_runnable: string[];
            /** @default [] */
            secrets: components["schemas"]["Secret"][];
        };
        /** @enum {string} */
        Role: "owner" | "approver" | "member" | "viewer";
        Round: {
            number: number;
            status: components["schemas"]["RoundStatus"];
            by: string;
            /** Format: date-time */
            opened_at: string;
            /** @default null */
            closed_at: string | null;
            /** @default null */
            from_round: number | null;
            /** @default null */
            command_id: string | null;
            /** @default  */
            text: string;
            /** @default [] */
            instructions: string[];
            /** @default [] */
            lines: number[];
            /** @default [] */
            files: components["schemas"]["ChangedPassages"][];
            /** @default [] */
            materials: string[];
            /** @default null */
            outcome: components["schemas"]["Outcome"] | null;
            model: string;
            spent_usd: string;
            /** @default 0 */
            working_seconds: number;
        };
        /** @description Starts the round that makes what was decided and what Dobby still has to do. */
        RoundCreate: {
            /** @default null */
            limits?: components["schemas"]["LimitsInput"] | null;
        };
        /** @description As it was when it ended. */
        RoundDetail: {
            number: number;
            status: components["schemas"]["RoundStatus"];
            by: string;
            /** Format: date-time */
            opened_at: string;
            /** @default null */
            closed_at: string | null;
            /** @default null */
            from_round: number | null;
            /** @default null */
            command_id: string | null;
            /** @default  */
            text: string;
            /** @default [] */
            instructions: string[];
            /** @default [] */
            lines: number[];
            /** @default [] */
            files: components["schemas"]["ChangedPassages"][];
            /** @default [] */
            materials: string[];
            /** @default null */
            outcome: components["schemas"]["Outcome"] | null;
            model: string;
            spent_usd: string;
            /** @default 0 */
            working_seconds: number;
            brief: components["schemas"]["Brief"];
            limits: components["schemas"]["Limits"];
            /** @default [] */
            checks: components["schemas"]["Check"][];
            /** @default [] */
            choices: components["schemas"]["Choice"][];
            /** @default [] */
            conflicts: components["schemas"]["Conflict"][];
            /** @default {} */
            versions: {
                [key: string]: number;
            };
            /** @default [] */
            sources: number[];
        };
        /** @enum {string} */
        RoundStatus: "open" | "done" | "set_aside";
        Rule: {
            text: string;
            quote: string;
            /** @default  */
            place: string;
        };
        /** @description Words of a person that change a line. The line keeps its text; these count more. */
        SaidLater: {
            command_id: string;
            words: string;
            /** @default  */
            suggestion: string;
        };
        SearchProvider: {
            key: string;
            configured: boolean;
            healthy: boolean | null;
            /** @default  */
            detail: string;
        };
        /** @description Where something stands that looks like a secret. Never the value. */
        Secret: {
            kind: string;
            /** @default  */
            member: string;
            line: number;
            /** @default  */
            last: string;
        };
        /** @description What a pasted text seems to be, judged by its form alone. Nobody was asked. */
        SecretGuess: {
            /** @default null */
            preset: string | null;
            /** @default null */
            method: components["schemas"]["SignInMethod"] | null;
            kind: string;
            /** @default [] */
            needs: string[];
            /** @default {} */
            found: {
                [key: string]: string;
            };
            message: string;
            /** @default  */
            warning: string;
        };
        Session: {
            person: components["schemas"]["Person"] | null;
            needs_sign_in: boolean;
        };
        Settings: {
            organisation: components["schemas"]["OrganisationPolicy"];
            defaults: components["schemas"]["Limits"];
            /** @default null */
            default_model: string | null;
            /** @default null */
            review_model: string | null;
            /** @default 3 */
            max_parallel_jobs: number;
            /** @default 3 */
            max_assistants: number;
            /** @default true */
            learn_from_jobs: boolean;
            /** @default UTC */
            timezone: string;
        };
        SettingsInput: {
            organisation: components["schemas"]["OrganisationPolicyInput"];
            defaults: components["schemas"]["LimitsInput"];
            /** @default null */
            default_model?: string | null;
            /** @default null */
            review_model?: string | null;
            /** @default 3 */
            max_parallel_jobs?: number;
            /** @default 3 */
            max_assistants?: number;
            /** @default true */
            learn_from_jobs?: boolean;
            /** @default UTC */
            timezone?: string;
        };
        SheetPreview: {
            name: string;
            rows: (string | null)[][];
            /** @default {} */
            formulas: {
                [key: string]: string;
            };
            /** @default false */
            truncated: boolean;
        };
        /** @description What an answer would put into the work at one of the places. */
        Shows: {
            spot: number;
            /** @default null */
            becomes: string | null;
            /** @default  */
            adds: string;
        };
        SignIn: {
            name: string;
            /** @default  */
            passcode?: string;
        };
        /**
         * @description How Dobby shows a gateway who is calling.
         * @enum {string}
         */
        SignInMethod: "none" | "key" | "aws" | "google" | "entra" | "oauth";
        Source: {
            id: string;
            number: number;
            kind: components["schemas"]["SourceKind"];
            title: string;
            /** @default  */
            author: string;
            /** @default  */
            publisher: string;
            /** @default null */
            published_at: string | null;
            /** @default  */
            version: string;
            /** @default null */
            url: string | null;
            /** @default null */
            file_id: string | null;
            /** Format: date-time */
            retrieved_at: string;
            sha256: string;
            /** @default false */
            private: boolean;
            /** @default 0 */
            size_chars: number;
        };
        /** @enum {string} */
        SourceKind: "web" | "file" | "tool" | "person";
        /** @enum {string} */
        SourceMode: "open" | "supplied_only";
        SourceText: {
            source: components["schemas"]["Source"];
            text: string;
        };
        SpendEntry: {
            id: string;
            purpose: components["schemas"]["SpendPurpose"];
            model: string;
            /** @default null */
            strand_id: string | null;
            reserved_usd: string;
            actual_usd: string | null;
            basis: components["schemas"]["CostBasis"];
            /** @default 0 */
            input_tokens: number;
            /** @default 0 */
            cached_tokens: number;
            /** @default 0 */
            output_tokens: number;
            /** @default  */
            provider: string;
            settled: boolean;
            /** Format: date-time */
            at: string;
        };
        /** @enum {string} */
        SpendPurpose: "triage" | "work" | "delegated" | "review" | "retry" | "summary" | "probe" | "learning" | "closing";
        SpendSummary: {
            spent_usd: string;
            reserved_usd: string;
            round_usd: string;
            limit_usd: string | null;
            /** @default 0 */
            unknown_calls: number;
            /** @default 0 */
            calls: number;
            /** @default 0 */
            input_tokens: number;
            /** @default 0 */
            cached_tokens: number;
            /** @default 0 */
            output_tokens: number;
            /** @default {} */
            by_purpose: {
                [key: string]: string;
            };
        };
        /**
         * @description A place in one version of a file.
         *
         *     `kind` is that of `Place`, or "words", or "file" for all of it. Code has looked up everything
         *     but `part`: `text_start` and `text_end` are offsets into `DeliverableContent.text`, in UTF-16
         *     units, and None where the place is not in a text.
         */
        Spot: {
            kind: string;
            /** @default  */
            words: string;
            /** @default  */
            path: string;
            /** @default null */
            start: number | null;
            /** @default null */
            end: number | null;
            /** @default  */
            cells: string;
            /** @default  */
            selector: string;
            /** @default [] */
            steps: string[];
            deliverable_id: string;
            version: number;
            /** @default null */
            text_start: number | null;
            /** @default null */
            text_end: number | null;
            /** @default  */
            part: string;
        };
        /** @description Shown as its own state: the job is running but is learning nothing new. */
        Stall: {
            /** Format: date-time */
            since: string;
            steps: number;
            obstacle: string;
            response: string;
        };
        /**
         * @description Whether what a person said still binds the agents.
         * @enum {string}
         */
        Standing: "in_force" | "covered" | "withdrawn";
        StandingWork: {
            id: string;
            title: string;
            request: string;
            trigger: components["schemas"]["Trigger"];
            limits: components["schemas"]["Limits"];
            /** @default null */
            model: string | null;
            notify: components["schemas"]["NotifyWhen"];
            /** @default [] */
            recipients: string[];
            /** @default true */
            run_if_missed: boolean;
            /** @default null */
            ends_at: string | null;
            /** @default null */
            max_runs: number | null;
            /** @default 0 */
            runs: number;
            active: boolean;
            /** @default  */
            end_reason: string;
            /** @default null */
            next_run_at: string | null;
            /** @default null */
            last_run_at: string | null;
            /** @default null */
            last_job_id: string | null;
            /** @default  */
            last_change: string;
            /** @default [] */
            answers: components["schemas"]["KeptAnswer"][];
            /** Format: date-time */
            created_at: string;
        };
        StandingWrite: {
            title: string;
            request: string;
            trigger: components["schemas"]["TriggerInput"];
            /** @default null */
            limits?: components["schemas"]["LimitsInput"] | null;
            /** @default null */
            model?: string | null;
            /** @default on_change */
            notify?: components["schemas"]["NotifyWhen"];
            /** @default [] */
            recipients?: string[];
            /** @default true */
            run_if_missed?: boolean;
            /** @default null */
            ends_at?: string | null;
            /** @default null */
            max_runs?: number | null;
            /** @default true */
            active?: boolean;
        };
        /** @description What Dobby has to do before the job is complete, and needs nobody's decision for. */
        StillToDo: {
            id: string;
            names: string[];
            does: string;
            /** @default  */
            note: string;
            /** @default false */
            unchecked: boolean;
            /** @default false */
            may_leave: boolean;
            /** @default [] */
            spots: components["schemas"]["Spot"][];
            /** @default [] */
            clause_ids: string[];
            covers: string[];
        };
        /** @description An agent working on the job. The lead stays accountable for the combined result. */
        Strand: {
            id: string;
            role: components["schemas"]["StrandRole"];
            title: string;
            /** @default  */
            assignment: string;
            model: string;
            status: string;
            /** @default 0 */
            steps: number;
            spent_usd: string;
            /** @default  */
            activity: string;
            /** @default  */
            result: string;
            /** @default 1 */
            round: number;
            /** @default [] */
            lines: number[];
            /** @default [] */
            sources: string[];
            /** @default [] */
            facts: string[];
            /** @default [] */
            claims: number[];
        };
        /** @enum {string} */
        StrandRole: "lead" | "assistant";
        /** @description What Dobby would keep from this job for later ones. It is used only after a yes. */
        Suggestion: {
            text: string;
            words: string;
            /** @default null */
            earlier_job_id: string | null;
            /** @default  */
            earlier_title: string;
        };
        SuggestionAnswer: {
            keep: boolean;
        };
        /**
         * @description Does the passage support the claim? Judged by a reviewer that never sees the worker's story.
         * @enum {string}
         */
        Support: "not_judged" | "supported" | "partial" | "overstated" | "insufficient" | "contradicted" | "error";
        SystemPart: {
            name: string;
            ok: boolean;
            /** @default  */
            detail: string;
        };
        SystemStatus: {
            version: string;
            parts: components["schemas"]["SystemPart"][];
            isolation: string;
            /** @default  */
            isolation_problem: string;
            search: components["schemas"]["SearchProvider"][];
            /** @default false */
            email_ready: boolean;
        };
        TimeSummary: {
            working_seconds: number;
            waiting_seconds: number;
            working_limit_seconds: number | null;
            deadline_at: string | null;
            /** @default null */
            unlikely_to_fit: string | null;
            /** @default 0 */
            round_working_seconds: number;
        };
        TraceEvent: {
            seq: number;
            job_id: string | null;
            type: string;
            actor: string;
            /** Format: date-time */
            at: string;
            data: {
                [key: string]: unknown;
            };
        };
        /** @description A paired comparison on unfamiliar tasks at equal budgets. */
        Trial: {
            id: string;
            subject: string;
            status: string;
            /** @default 0 */
            planned: number;
            /** @default 0 */
            cases: number;
            /** @default 0 */
            better: number;
            /** @default 0 */
            worse: number;
            /** @default 0 */
            same: number;
            baseline_cost_usd: string;
            candidate_cost_usd: string;
            /** @default  */
            conclusion: string;
            /** @default  */
            explanation: string;
            /** @default  */
            model: string;
            /** Format: date-time */
            at: string;
        };
        Trigger: {
            kind: components["schemas"]["TriggerKind"];
            /** @default  */
            cron: string;
            /** @default UTC */
            timezone: string;
            /** @default null */
            at: string | null;
            /** @default  */
            url: string;
            /** @default 60 */
            every_minutes: number;
            /** @default  */
            hook_path: string;
        };
        TriggerInput: {
            kind: components["schemas"]["TriggerKind"];
            /** @default  */
            cron?: string;
            /** @default UTC */
            timezone?: string;
            /** @default null */
            at?: string | null;
            /** @default  */
            url?: string;
            /** @default 60 */
            every_minutes?: number;
            /** @default  */
            hook_path?: string;
        };
        /** @enum {string} */
        TriggerKind: "cron" | "once" | "webhook" | "page_change";
        /** @description What finished jobs have cost here. Absent until there are enough to say. */
        TypicalCost: {
            jobs: number;
            median_usd: string;
            high_usd: string;
            median_minutes: number;
        };
        /** @enum {string} */
        UseOrigin: "default" | "guessed" | "chosen" | "inferred";
        /**
         * @description Where somebody uses a result, which decides what the app offers first.
         * @enum {string}
         */
        Used: "here" | "paper" | "elsewhere";
        /**
         * @description Kinds of authority. Permission for one never implies another.
         * @enum {string}
         */
        Verb: "inspect" | "draft" | "change" | "share" | "publish" | "spend";
        /** @description The person's own judgement of a finished job: the independent outcome for calibration. */
        Verdict: {
            correct: boolean;
            /** @default  */
            note: string;
            by: string;
            /** Format: date-time */
            at: string;
        };
        VerdictCreate: {
            correct: boolean;
            /** @default  */
            note?: string;
        };
        /** @description A person's own edit of a text deliverable. Changed passages are locked by default. */
        VersionCreate: {
            text: string;
            base_version: number;
            /** @default  */
            note?: string;
            /** @default true */
            lock_changes?: boolean;
        };
        VersionDiff: {
            deliverable_id: string;
            before: number;
            after: number;
            /** @default [] */
            parts: components["schemas"]["DiffPart"][];
            /** @default  */
            note: string;
        };
        /** @description Why something is so, from the records and never from a model. */
        Why: {
            title: string;
            by: string;
            /** @default null */
            at: string | null;
            /** @default null */
            event_seq: number | null;
            /** @default [] */
            rests_on: components["schemas"]["WhyRest"][];
            checked: string;
            /** @default  */
            if_wrong: string;
            /** @default  */
            open_ref: string;
        };
        /** @description One thing that something rests on, in the exact words. */
        WhyRest: {
            text: string;
            /** @default null */
            source_id: string | null;
            /** @default null */
            evidence_id: string | null;
            /** @default  */
            ref: string;
            /** @default false */
            guess: boolean;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type Act = components['schemas']['Act'];
export type Action = components['schemas']['Action'];
export type ActionChange = components['schemas']['ActionChange'];
export type ActionDecision = components['schemas']['ActionDecision'];
export type ActionStatus = components['schemas']['ActionStatus'];
export type Ask = components['schemas']['Ask'];
export type AskAnswer = components['schemas']['AskAnswer'];
export type Attention = components['schemas']['Attention'];
export type Away = components['schemas']['Away'];
export type Brief = components['schemas']['Brief'];
export type Capability = components['schemas']['Capability'];
export type ChangedFile = components['schemas']['ChangedFile'];
export type ChangedLine = components['schemas']['ChangedLine'];
export type ChangedPassages = components['schemas']['ChangedPassages'];
export type Check = components['schemas']['Check'];
export type CheckMethod = components['schemas']['CheckMethod'];
export type CheckStatus = components['schemas']['CheckStatus'];
export type CheckWaiver = components['schemas']['CheckWaiver'];
export type Choice = components['schemas']['Choice'];
export type ChoiceCriterion = components['schemas']['ChoiceCriterion'];
export type ChoiceOption = components['schemas']['ChoiceOption'];
export type ChoiceValue = components['schemas']['ChoiceValue'];
export type Claim = components['schemas']['Claim'];
export type ClaimKind = components['schemas']['ClaimKind'];
export type ClaimMark = components['schemas']['ClaimMark'];
export type Clause = components['schemas']['Clause'];
export type ClauseEdit = components['schemas']['ClauseEdit'];
export type ClauseOrigin = components['schemas']['ClauseOrigin'];
export type CodeChanges = components['schemas']['CodeChanges'];
export type Command = components['schemas']['Command'];
export type CommandCreate = components['schemas']['CommandCreate'];
export type CommandEdit = components['schemas']['CommandEdit'];
export type CommandKind = components['schemas']['CommandKind'];
export type CommandStatus = components['schemas']['CommandStatus'];
export type CommandTiming = components['schemas']['CommandTiming'];
export type Conflict = components['schemas']['Conflict'];
export type ConflictPosition = components['schemas']['ConflictPosition'];
export type Connection = components['schemas']['Connection'];
export type ConnectionTool = components['schemas']['ConnectionTool'];
export type ConnectionToolEdit = components['schemas']['ConnectionToolEdit'];
export type ConnectionWrite = components['schemas']['ConnectionWrite'];
export type CostBasis = components['schemas']['CostBasis'];
export type Coverage = components['schemas']['Coverage'];
export type Decision = components['schemas']['Decision'];
export type Deliverable = components['schemas']['Deliverable'];
export type DeliverableContent = components['schemas']['DeliverableContent'];
export type DeliverableKind = components['schemas']['DeliverableKind'];
export type DeliverableVersion = components['schemas']['DeliverableVersion'];
export type Desk = components['schemas']['Desk'];
export type DiffPart = components['schemas']['DiffPart'];
export type Digest = components['schemas']['Digest'];
export type Effect = components['schemas']['Effect'];
export type EffectiveLimits = components['schemas']['EffectiveLimits'];
export type EndedBy = components['schemas']['EndedBy'];
export type EntraCloud = components['schemas']['EntraCloud'];
export type ErrorBody = components['schemas']['ErrorBody'];
export type ErrorDetail = components['schemas']['ErrorDetail'];
export type Evidence = components['schemas']['Evidence'];
export type Fact = components['schemas']['Fact'];
export type FileInfo = components['schemas']['FileInfo'];
export type FileOrigin = components['schemas']['FileOrigin'];
export type Gap = components['schemas']['Gap'];
export type Gateway = components['schemas']['Gateway'];
export type GatewayPreset = components['schemas']['GatewayPreset'];
export type GatewaySignIn = components['schemas']['GatewaySignIn'];
export type GatewaySignInWrite = components['schemas']['GatewaySignInWrite'];
export type GatewayWrite = components['schemas']['GatewayWrite'];
export type Given = components['schemas']['Given'];
export type Guess = components['schemas']['Guess'];
export type Health = components['schemas']['Health'];
export type Importance = components['schemas']['Importance'];
export type ImportanceChange = components['schemas']['ImportanceChange'];
export type JobCard = components['schemas']['JobCard'];
export type JobCreate = components['schemas']['JobCreate'];
export type JobDetail = components['schemas']['JobDetail'];
export type JobMode = components['schemas']['JobMode'];
export type JobPeople = components['schemas']['JobPeople'];
export type JobStatus = components['schemas']['JobStatus'];
export type Kept = components['schemas']['Kept'];
export type KeptAbout = components['schemas']['KeptAbout'];
export type KeptAnswer = components['schemas']['KeptAnswer'];
export type KeptRevert = components['schemas']['KeptRevert'];
export type KeptUsed = components['schemas']['KeptUsed'];
export type KeptVersion = components['schemas']['KeptVersion'];
export type KeptWrite = components['schemas']['KeptWrite'];
export type LearningReport = components['schemas']['LearningReport'];
export type Letters = components['schemas']['Letters'];
export type LimitSource = components['schemas']['LimitSource'];
export type Limits = components['schemas']['Limits'];
export type LimitsInput = components['schemas']['LimitsInput'];
export type LiveEvent = components['schemas']['LiveEvent'];
export type Located = components['schemas']['Located'];
export type LockedPassage = components['schemas']['LockedPassage'];
export type Look = components['schemas']['Look'];
export type LookAt = components['schemas']['LookAt'];
export type LookBox = components['schemas']['LookBox'];
export type LookColour = components['schemas']['LookColour'];
export type LookLayout = components['schemas']['LookLayout'];
export type Material = components['schemas']['Material'];
export type MaterialChange = components['schemas']['MaterialChange'];
export type MaterialIn = components['schemas']['MaterialIn'];
export type MaterialUse = components['schemas']['MaterialUse'];
export type Member = components['schemas']['Member'];
export type Milestone = components['schemas']['Milestone'];
export type Minor = components['schemas']['Minor'];
export type Missing = components['schemas']['Missing'];
export type ModelChange = components['schemas']['ModelChange'];
export type ModelEdit = components['schemas']['ModelEdit'];
export type ModelInfo = components['schemas']['ModelInfo'];
export type NotifyWhen = components['schemas']['NotifyWhen'];
export type OrganisationPolicy = components['schemas']['OrganisationPolicy'];
export type OrganisationPolicyInput = components['schemas']['OrganisationPolicyInput'];
export type Outcome = components['schemas']['Outcome'];
export type Passage = components['schemas']['Passage'];
export type PassageLock = components['schemas']['PassageLock'];
export type PastedSecret = components['schemas']['PastedSecret'];
export type Peek = components['schemas']['Peek'];
export type Permission = components['schemas']['Permission'];
export type Person = components['schemas']['Person'];
export type PersonWrite = components['schemas']['PersonWrite'];
export type Phase = components['schemas']['Phase'];
export type Place = components['schemas']['Place'];
export type PlaceInput = components['schemas']['PlaceInput'];
export type PresetField = components['schemas']['PresetField'];
export type Profile = components['schemas']['Profile'];
export type ProjectText = components['schemas']['ProjectText'];
export type PromptActivate = components['schemas']['PromptActivate'];
export type PromptVersion = components['schemas']['PromptVersion'];
export type Proof = components['schemas']['Proof'];
export type Provenance = components['schemas']['Provenance'];
export type Question = components['schemas']['Question'];
export type QuestionAnswer = components['schemas']['QuestionAnswer'];
export type Rate = components['schemas']['Rate'];
export type ReadBy = components['schemas']['ReadBy'];
export type ReadyAnswer = components['schemas']['ReadyAnswer'];
export type Receipt = components['schemas']['Receipt'];
export type Role = components['schemas']['Role'];
export type Round = components['schemas']['Round'];
export type RoundCreate = components['schemas']['RoundCreate'];
export type RoundDetail = components['schemas']['RoundDetail'];
export type RoundStatus = components['schemas']['RoundStatus'];
export type Rule = components['schemas']['Rule'];
export type SaidLater = components['schemas']['SaidLater'];
export type SearchProvider = components['schemas']['SearchProvider'];
export type Secret = components['schemas']['Secret'];
export type SecretGuess = components['schemas']['SecretGuess'];
export type Session = components['schemas']['Session'];
export type Settings = components['schemas']['Settings'];
export type SettingsInput = components['schemas']['SettingsInput'];
export type SheetPreview = components['schemas']['SheetPreview'];
export type Shows = components['schemas']['Shows'];
export type SignIn = components['schemas']['SignIn'];
export type SignInMethod = components['schemas']['SignInMethod'];
export type Source = components['schemas']['Source'];
export type SourceKind = components['schemas']['SourceKind'];
export type SourceMode = components['schemas']['SourceMode'];
export type SourceText = components['schemas']['SourceText'];
export type SpendEntry = components['schemas']['SpendEntry'];
export type SpendPurpose = components['schemas']['SpendPurpose'];
export type SpendSummary = components['schemas']['SpendSummary'];
export type Spot = components['schemas']['Spot'];
export type Stall = components['schemas']['Stall'];
export type Standing = components['schemas']['Standing'];
export type StandingWork = components['schemas']['StandingWork'];
export type StandingWrite = components['schemas']['StandingWrite'];
export type StillToDo = components['schemas']['StillToDo'];
export type Strand = components['schemas']['Strand'];
export type StrandRole = components['schemas']['StrandRole'];
export type Suggestion = components['schemas']['Suggestion'];
export type SuggestionAnswer = components['schemas']['SuggestionAnswer'];
export type Support = components['schemas']['Support'];
export type SystemPart = components['schemas']['SystemPart'];
export type SystemStatus = components['schemas']['SystemStatus'];
export type TimeSummary = components['schemas']['TimeSummary'];
export type TraceEvent = components['schemas']['TraceEvent'];
export type Trial = components['schemas']['Trial'];
export type Trigger = components['schemas']['Trigger'];
export type TriggerInput = components['schemas']['TriggerInput'];
export type TriggerKind = components['schemas']['TriggerKind'];
export type TypicalCost = components['schemas']['TypicalCost'];
export type UseOrigin = components['schemas']['UseOrigin'];
export type Used = components['schemas']['Used'];
export type Verb = components['schemas']['Verb'];
export type Verdict = components['schemas']['Verdict'];
export type VerdictCreate = components['schemas']['VerdictCreate'];
export type VersionCreate = components['schemas']['VersionCreate'];
export type VersionDiff = components['schemas']['VersionDiff'];
export type Why = components['schemas']['Why'];
export type WhyRest = components['schemas']['WhyRest'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
