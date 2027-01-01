# Security

What Dobby trusts, what it protects against, and what it does not. Read this before you let other
people use an installation, or point one at material that matters.

## Reporting a problem

Tell the owner of this repository privately, not in a public issue, and say how to reproduce it.
No address for such reports has been set up yet: the owner has to add one here.

## What is trusted, and how far

| | Trusted to | Not trusted to |
|---|---|---|
| The people of an installation | Do what their role allows: an owner everything; a member start jobs and steer their own; an approver also decide on actions in jobs they requested or are named for; a viewer look at jobs that name them | See jobs they have no part in, or change jobs of others |
| The model | Propose: text, tool calls, statements with quotes | Decide anything. Completion, permission, spending and whether a quote is in its source are computed by code from records, never read from the model's words |
| The gateway | Receive what the model is given to read, and answer | Keep it private beyond what its own terms say. Dobby can ask OpenRouter for providers that do not train on your data. For other gateways it goes by what you state, and naming one in `.env` counts as stating that it does not train on your data |
| Web pages, files, emails, results of tools | Be read as material | Give instructions. Text from outside is marked as such for the model, and no rule in Dobby gets authority from content |
| MCP servers | Offer tools | Have them used unseen. Each tool is held back until a person has accepted its exact definition; a changed definition has to be accepted again. What a server says about its tools' effects is shown as a claim nobody has verified |
| Code that a job writes and runs | Run in the sandbox | Reach the internet, a key, the database, other services, or this computer |

## What protects what

**Actions.** Anything with an effect outside a job (sending, changing, publishing, spending) goes
through one ledger. As shipped, all four ask a person first. The approval shows the exact content
that will leave, taken from the stored record, and what runs afterwards is those same bytes. If
anything changed in between, the approval no longer fits and the action is not carried out. One
approval allows one execution. If Dobby stops while an action is under way, the action is shown as
"may or may not have happened" and is never repeated by itself.

**Exposure.** A job remembers whether it has read private material, and whether it has read material
from outside. In a job that has done both, every action with an effect outside asks, whatever the
permissions say. This is the main defence against an instruction hidden
in a web page that tries to send your files somewhere. An action also asks while the job rests on a
guess that nobody has confirmed, and a raw web request always asks.

**Limits.** The organisation's limits are the outer bound. A job, a brief or a document
can narrow them and cannot widen them. What is kept for later jobs does neither. Money is reserved
before each model call, so a limit is not found out afterwards.

**Reading the web.** Dobby refuses addresses inside private networks, including after redirects
and by DNS tricks, unless a host is listed in `DOBBY_ALLOWED_PRIVATE_HOSTS`. It follows
`robots.txt` and says who it is.

**Gateways, token servers and connected systems** may stand in your own network or on this
computer, since people run them there. Link-local addresses and those where clouds hand out
credentials to their machines (`169.254.0.0/16`, `fe80::/10`, `168.63.129.16`, `100.100.100.200`
and the like) are refused, however they are written, and also when a name leads to one: the name is
looked up again for each request, and the request goes to the address that was checked. Behind a
company proxy that alone can look a name up, the proxy decides.

**The web app.** The API answers only to names it knows (`localhost` and `DOBBY_ALLOWED_HOSTS`),
and accepts changes only from its own page, so another website open in your browser cannot drive
it. The page loads nothing from other hosts. Websites and HTML that a job made are shown in a
frame without access to the page around them or to your session. For one press in such a page the
app opens one link that stands in its file, saves one file of data or copies once. A link can carry
in its address what the job had read, so look where it leads if the job has met hostile pages.

**Credentials.** Keys of gateways, tokens of MCP servers and webhook tokens are encrypted in the
database with AES-256-GCM. Each is bound to its row and its host, so one that is copied elsewhere
does not open and is never sent to another host. The API returns no key, only the last four
characters. Passcodes are stored as scrypt hashes, and wrong ones lock a name for a growing time.
Credentials are filtered out of the logs, and so are the addresses of webhooks and of previews.

**Secrets in what you hand over.** Dobby looks for private keys, passwords in settings and the
tokens of common services in the request, in instructions, in answers and in files, also inside a
project. What it finds is kept from the models: in everything that is sent to a gateway, the value
is replaced by `[hidden 1]`, also where a program printed it, with line numbers or as part of a
diff. The database notes kind and place, never the value. The files themselves are not changed, and
programs in the sandbox, which has no way out, see the real values. You can let the models see the
secrets of one file. Before a job ends, a check looks for the same values in what it made and in
what it proposes to send.

**Archives.** A project comes as a zip. Dobby looks through its list of contents and refuses one
with paths or links that lead out of it, with more than 5,000 files, with more than 1 GB, or that
unpacks to far more than it seems. It is unpacked only in the sandbox.

**Containers.** The API, the worker, the web server and the sandbox run without root, without
Linux capabilities, with a read-only file system, and may not gain privileges. The search service
runs without root and capabilities. The database is the stock Postgres image with its own
defaults. Only the web server has a port on your computer, and as shipped only this computer can
reach it. The database is on a network with no way out.

## The sandbox

The sandbox runs the code a job writes and opens the files it makes (LibreOffice, Chromium). The
code is the model's, and the model may have read hostile text, so the code is treated as hostile.

What holds it:

- It is a container of its own, on a network on which nothing else listens and from which not even
  this computer is reachable. The worker calls the sandbox; the sandbox cannot call anything.
- It has no key, no credential and no access to the database or to files of other services. The
  one secret it has is the token the worker uses to call it.
- No root, no capabilities, read-only file system, and limits on memory, processors and the number
  of processes. A run with more than 400 processes and threads is ended, so that it takes none from
  the others.
- Each run is confined by Landlock to the folder of its own job. When the sandbox starts, it tries
  to get out in several ways and reports what it finds; Setup, Health shows the result.

What it does not protect against:

- **A kernel without Landlock.** The container still holds, but jobs running at the same moment
  could read each other's files, and the sandbox's token. Setup, Health then says "Reduced".
  Docker Desktop is reported to have Landlock from version 4.60.
- **Even with Landlock:** a program can read the command lines of other programs in the sandbox;
  it can connect to Unix sockets, so a hostile program running in the second in which LibreOffice
  starts for another job could send it a command; it can change the permissions of folders, which
  can disturb another job but not open it. [sandbox/README.md](../sandbox/README.md) has the
  details.
- **A flaw in the kernel or in Docker.** A container is not a virtual machine. On Docker Desktop
  the containers run inside a virtual machine, which adds a wall; on Linux they share the kernel
  of your computer.
- **Using up what it was given.** A job can use the sandbox's whole memory and processor share and
  slow other jobs down.
- **What the code computes.** The sandbox keeps code in; it does not make the code right. That is
  what the checks are for.

## What Dobby does not protect against

- **The gateway and the model provider see what the model reads.** Choose them as you would choose
  anybody you hand documents to.
- **Somebody with access to this computer or to Docker.** The master key is in a volume beside the
  database. Encryption protects a copy of the database, not a machine on which both can be read.
  Keys in `.env` are plain text.
- **An installation without passcodes.** Whoever can reach the page is the owner. That is safe
  only while the port is bound to `127.0.0.1` and you trust everybody who uses this computer.
- **Somebody who wants to lock you out.** Whoever can reach the page and knows a name can go on
  entering wrong passcodes for it, and the person then cannot sign in. Sessions that are open go on.
  [OPERATIONS.md](OPERATIONS.md#passcodes) says how to lift the lock.
- **Previews in some browsers.** A page that a job made runs its scripts in the preview. They cannot
  load or send anything, and in browsers that know the header `Connection-Allowlist` (Chrome, where
  this was tried) they reach no other computer at all. In other browsers a script can still look up
  a name, open a WebRTC connection or lead its own frame to another address, and hide words of the
  page in that. If a job has read private material and hostile pages, look at its website in such a
  browser only when you trust it.
- **A network you do not trust.** Dobby speaks plain HTTP. To use it across a network, put a
  reverse proxy with TLS in front of it; see [OPERATIONS.md](OPERATIONS.md#letting-other-people-in).
- **Every secret.** Dobby looks for common kinds by their form and can miss some: a password in the
  middle of a sentence, one that is an ordinary word or has fewer than eight characters, or one in
  the part of a very long file that Dobby did not read itself. It hides what it found, and the
  larger piece of a long value that was cut in two. A program that turns a value into another form,
  such as base64, uncovers it. Take out what no job needs before you hand it over.
- **Hidden instructions, completely.** Marking outside text, the exposure rule and approvals limit
  what an instruction hidden in a page can cause. They do not stop a model from being misled about
  what to write. Statements must quote their sources, and a second look judges whether the quote
  supports them, which catches much of it, not all.
- **A wrong approval.** What you approve is carried out. The approval page shows exactly what will
  leave and where to; read it.
- **Several small questions to a connected system.** Once a job has read private material, a
  question to a connected system goes to a person first if the agent chose words for it that are
  not in the request, on a public page it read or in that system. Known words and short numbers are
  let through, or nothing could be looked up. Many such questions together can still say a little
  about what the job has read.
- **What a file loads that you handed over.** If your own Word or PowerPoint file has a picture or a
  template at another address, a changed copy still has it. An address that Dobby's work adds is
  found by the check that the file opens.
- **What was quoted from a file you took out of a job.** Those the job is shared with can no longer
  open the file or its text. Passages that the result rests on stay with it.
- **Names and titles of the files you supply.** The agent is told them with the request, before it
  opens any file, also the names of the layouts in one that is there for its look, and a job counts
  as having read private material only once it has opened one. A file name that is itself a secret
  can therefore leave the job without that extra question. Rename such a file first.
- **MCP servers you accept.** A tool you accepted runs on somebody else's server with the
  arguments the model gives it.

## What has been tested

The parts above have tests of their own, including attempts to get out of the sandbox that run
inside the built image under the restrictions that compose applies, and each part was reviewed by
somebody who tried to break it. On the Linux machine where Dobby was built, the sandbox reported
that every attempt to get out was refused.

There has been no review by an outside security specialist, no test on Docker Desktop, and no use
with a real model, so no hostile page has been put before a real model in Dobby.
