Dear Editor,

Please consider the enclosed manuscript, "Rust-native and conventional stacks for real-time predictive maintenance: a controlled comparison of prediction services, browser front ends and learning frameworks", for publication.

Predictive maintenance services are judged mostly by the accuracy of their models, yet the software that runs the models continuously decides what the service costs to operate, how it behaves under bursts of messages, how quickly it recovers and what the operator sees. We built one platform in five complete variants (Rust with Svelte; Python and Java, each with React and with Angular) together with four prediction services (Rust, Java, and Python in an untuned and a tuned variant) that serve two model families and reproduce a common reference computation to within 2e-7 in predicted probability, and compared them under a single open-loop protocol with pinned processors, five independent runs per condition, a record of the host's clock for every run and non-parametric statistics. The same neural network was also trained in Burn, PyTorch, TensorFlow and hand-written NumPy and Java code from identical initial weights and batch order, and the forecasting models were evaluated on a synthetic fleet and on the NASA C-MAPSS benchmark.

The main findings are that the Rust service sustains 1.2 times the throughput of the Java service, 13 times that of a conventional Python service and 3.9 times that of a Python service tuned with the packages it already uses, on the same processors, while using 11 MB of memory against 296, 334 and 186 MB, that it recovers from a forced kill in about 10 ms against 0.3 to 0.7 s, and that the latency seen by the operator is the same (49 to 56 ms) in all five stacks because a shared update-batching window dominates it. The paper reports the negative and null results as such: latency does not separate Rust from Java at moderate load, the smallest front end is not the fastest to update, and the framework comparison finds identical accuracy. It also shows that the size of the advantage depends on how the Python service is built and on the model it serves, and that the throughput of the laptop used for the measurements varies by a factor of 2.8 with its clock while the CPU cost of a request in cycles does not; the conclusions therefore rest on ratios within a session and on cycles per request.

We are not aware of an earlier study that measures complete stacks, from the service through the browser to the learning framework, under one protocol with a verified shared model. All code, the data generator, the trained models, the raw measurements and the scripts that regenerate every table are public, and the NASA data are available from their original source.

The manuscript has not been published and is not under consideration elsewhere. The declarations required by the journal accompany the submission.

Yours sincerely,

Bharath S
Alliance University, Bengaluru, India
