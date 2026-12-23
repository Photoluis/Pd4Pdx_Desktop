/*
LDPC testbench
Copyright 2018 Ahmet Inan <xdsopl@gmail.com>

Transformed into external decoder for third-party applications
Copyright 2019 <pabr@pabr.org>
*/

#include <stdlib.h>
#include <unistd.h>
#include <iostream>
#include <iomanip>
#include <random>
#include <cmath>
#include <cassert>
#include <chrono>
#include <cstring>
#include <algorithm>
#include <functional>
#include "testbench.hh"
#include "algorithms.hh"
#include <fcntl.h>

#ifndef F_SETPIPE_SZ
// ESP32_PDX_DATV (IZ7PDX): on Windows/MSYS2 the pipes stay at 64 KiB. leandvb writes the next batch while this helper
// writes the decoded one: with small pipes both block. Two threads keep reading stdin and writing stdout through
// queues in memory, so this process never stops leandvb.
#include <thread>
#include <mutex>
#include <condition_variable>
#include <deque>
#include <vector>
struct ByteQueue {
	std::deque<std::vector<char>> q;
	std::mutex m;
	std::condition_variable cv;
	bool eof = false;
	void push(std::vector<char> v) { { std::lock_guard<std::mutex> l(m); q.push_back(std::move(v)); } cv.notify_one(); }
	void close() { { std::lock_guard<std::mutex> l(m); eof = true; } cv.notify_all(); }
	bool pop(std::vector<char> &v) {
		std::unique_lock<std::mutex> l(m);
		cv.wait(l, [&]{ return !q.empty() || eof; });
		if ( q.empty() ) return false;
		v = std::move(q.front()); q.pop_front(); return true;
	}
};
static ByteQueue in_q, out_q;
static std::vector<char> in_cur;
static size_t in_pos = 0;
static void in_thread() {
	for (;;) {
		std::vector<char> b(65536);
		ssize_t n = read(0, b.data(), b.size());
		if ( n <= 0 ) break;
		b.resize(n);
		in_q.push(std::move(b));
	}
	in_q.close();
}
static void out_thread() {
	std::vector<char> b;
	while ( out_q.pop(b) )
		for ( size_t pos = 0; pos < b.size(); ) {
			ssize_t nw = write(1, b.data() + pos, b.size() - pos);
			if ( nw <= 0 ) exit(0);
			pos += nw;
		}
}
static bool read_exact(void *dst, size_t n) {   // false at the end of the input
	char *d = (char*)dst;
	while ( n ) {
		if ( in_pos == in_cur.size() ) {
			if ( ! in_q.pop(in_cur) ) return false;
			in_pos = 0;
		}
		size_t k = std::min(n, in_cur.size() - in_pos);
		memcpy(d, in_cur.data() + in_pos, k);
		in_pos += k; d += k; n -= k;
	}
	return true;
}
#endif

#if 0
#include "flooding_decoder.hh"
static const int TRIALS = 50;
#else
#include "layered_decoder.hh"
static const int TRIALS = 25;
#endif

LDPCInterface *create_ldpc(char *standard, char prefix, int number);

void fail(const char *msg) {
	std::cerr << "** plugin: " << msg << std::endl;
	exit(1);
}
void fatal(const char *msg) {
	fprintf(stderr, "** plugin: ");
	perror(msg);
	exit(1);
}

void usage(const char *name, FILE *f, int c, const char *info=NULL) {
	fprintf(f, "Usage: %s [--standard DVB-S2] --modcod INT [--shortframes] [--batch 1..32]  < FECFRAMES.int8  > FECFRAMES.int8\n", name);
	if ( info ) fprintf(f, "** Error while processing '%s'\n", info);
	exit(c);
}

int main(int argc, char **argv)
{
	const char *standard = "DVB-S2";
	int modcod = -1;
	bool shortframes = false;
	int batch = 32;   // ESP32_PDX_DATV (IZ7PDX, as Pd4Pdx v0071k): FECFRAMEs per batch, 1..32 (latency)
	for ( int i=1; i<argc; ++i ) {
		if      ( ! strcmp(argv[i],"--standard") && i+1<argc ) standard = argv[++i];
		else if ( ! strcmp(argv[i],"--modcod") && i+1<argc )   modcod = atoi(argv[++i]);
		else if ( ! strcmp(argv[i],"--shortframes") )          shortframes = true;
		else if ( ! strcmp(argv[i],"--batch") && i+1<argc )    batch = atoi(argv[++i]);
		else if ( ! strcmp(argv[i],"-h") )                     usage(argv[0], stdout, 0);
		else                                                   usage(argv[0], stderr, 1, argv[i]);
	}

	if ( strcmp(standard, "DVB-S2") ) fail("Only DVB-S2 is supported.");
	if ( modcod<0 || modcod>31 ) usage(argv[0], stderr, 1);
	if ( batch<1 || batch>32 ) usage(argv[0], stderr, 1, "--batch 1..32");

	typedef NormalUpdate<simd_type> update_type;
	//typedef SelfCorrectedUpdate<simd_type> update_type;

	//typedef MinSumAlgorithm<simd_type, update_type> algorithm_type;
	//typedef OffsetMinSumAlgorithm<simd_type, update_type, FACTOR> algorithm_type;
	typedef MinSumCAlgorithm<simd_type, update_type, FACTOR> algorithm_type;
	//typedef LogDomainSPA<simd_type, update_type> algorithm_type;
	//typedef LambdaMinAlgorithm<simd_type, update_type, 3> algorithm_type;
	//typedef SumProductAlgorithm<simd_type, update_type> algorithm_type;

	LDPCDecoder<simd_type, algorithm_type> decode;

	// DVB-S2 MODCOD definitions
	static const char *mc_tabnames[2][32] = {  // [shortframes][modcod]
	  { // Normal frames
	    0,"B1","B2","B3","B4","B5","B6","B7",
	    "B8","B9","B10","B11","B5","B6","B7","B9",
	    "B10","B11","B6","B7","B8","B9","B10","B11",
	    "B7","B8","B8","B10","B11",0,0,0
	  },
	  { // Short frames
	    0,"C1","C2","C3","C4","C5","C6","C7",
	    "C8","C9","C10",0,"C5","C6","C7","C9",
	    "C10",0,"C6","C7","C8","C9","C10",0,
	    "C7","C8","C8","C10",0,0,0,0
	  }
	};

	const char *tabname = mc_tabnames[shortframes][modcod];
	if ( ! tabname ) fail("unsupported modcod");
	LDPCInterface *ldpc = create_ldpc((char*)"S2", tabname[0], atoi(tabname+1));
	if (!ldpc) {
		std::cerr << "no such table!" << std::endl;
		return -1;
	}
	const int CODE_LEN = ldpc->code_len();
	const int DATA_LEN = ldpc->data_len();

	decode.init(ldpc);
	
	int BLOCKS = batch;
	code_type *code = new code_type[BLOCKS * CODE_LEN];
	void *aligned_buffer = aligned_alloc(sizeof(simd_type), sizeof(simd_type) * CODE_LEN);
	simd_type *simd = reinterpret_cast<simd_type *>(aligned_buffer);

	// Expect LLR values in int8_t format.
	if ( sizeof(code_type) != 1 ) fail("Bug: Unsupported code_type");

#ifndef F_SETPIPE_SZ
	std::thread(in_thread).detach();
	std::thread writer(out_thread);
#endif
	while ( true ) {
		ssize_t iosize = BLOCKS * CODE_LEN * sizeof(*code);
#ifndef F_SETPIPE_SZ
		if ( ! read_exact(code, iosize) ) { out_q.close(); writer.join(); exit(0); }
#else
		for ( ssize_t pos=0; pos<iosize; ) {
			int nr = read(0, code+pos, iosize-pos);
			if ( ! nr ) exit(0);
			if ( nr < 0 ) fatal("read");
			pos += nr;
		}
#endif
	  
		int iterations = 0;
		int num_decodes = 0;
		for (int j = 0; j < BLOCKS; j += SIMD_WIDTH) {
			int blocks = j + SIMD_WIDTH > BLOCKS ? BLOCKS - j : SIMD_WIDTH;
			for (int n = 0; n < blocks; ++n)
				for (int i = 0; i < CODE_LEN; ++i)
					reinterpret_cast<code_type *>(simd+i)[n] = code[(j+n)*CODE_LEN+i];
			int trials = TRIALS;
			int count = decode(simd, simd + DATA_LEN, trials, blocks);
			++num_decodes;
			for (int n = 0; n < blocks; ++n)
				for (int i = 0; i < CODE_LEN; ++i)
					code[(j+n)*CODE_LEN+i] = reinterpret_cast<code_type *>(simd+i)[n];
			if (count < 0) {
				iterations += blocks * trials;
				std::cerr << "decoder failed at converging to a code word in " << trials << " trials" << std::endl;
			} else {
				iterations += blocks * (trials - count);
			}
		}

		for (int i = 0; i < BLOCKS * CODE_LEN; ++i)
			assert(!std::isnan(code[i]));

#ifndef F_SETPIPE_SZ
		out_q.push(std::vector<char>((char*)code, (char*)code + iosize));
#else
		for ( ssize_t pos=0; pos<iosize; ) {
		  ssize_t nw = write(1, code+pos, iosize-pos);
		  if ( ! nw ) exit(0);
		  if ( nw < 0 ) fatal("write");
		  pos += nw;
		}
#endif
	}  // main loop


	delete ldpc;

	free(aligned_buffer);
	delete[] code;

	return 0;
}
